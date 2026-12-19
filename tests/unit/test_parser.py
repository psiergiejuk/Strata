from __future__ import annotations

import json

import pytest

from strata.frontend.parser import parse
from strata.ir.span import ParseError


def test_parse_exit_42_produces_canonical_core4_ir(sample_core4_exit42):
    ir = parse("exit(42)", filename="main.core")
    assert ir == sample_core4_exit42
    # Must be strictly JSON-serializable without custom encoders
    roundtrip = json.loads(json.dumps(ir))
    assert roundtrip == ir


def test_parse_exit_with_whitespace_and_comments():
    src = "# header\n\n  exit(0)\n"
    ir = parse(src, filename="zero.core")
    stmt = ir["body"][0]
    assert stmt["node"] == "ExitStmt"
    assert stmt["span"] == {"file": "zero.core", "line": 3, "col": 3}
    assert stmt["code"]["value"] == 0
    assert stmt["code"]["span"] == {"file": "zero.core", "line": 3, "col": 8}


def test_parse_negative_exit_code():
    ir = parse("exit(-1)", filename="neg.core")
    assert ir["body"][0]["code"]["value"] == -1
    assert ir["body"][0]["code"]["type"] == "i64"


def test_parse_print_hello_strata():
    ir = parse('print("Hello, STRATA!")', filename="hello.core")
    assert ir == {
        "node": "Program",
        "layer": "core4",
        "span": {"file": "hello.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "PrintStmt",
                "layer": "core4",
                "span": {"file": "hello.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "value": {
                    "node": "StrLit",
                    "layer": "core4",
                    "type": "[]u8",
                    "value": "Hello, STRATA!",
                    "span": {"file": "hello.core", "line": 1, "col": 7},
                    "tags": [],
                },
            }
        ],
    }


def test_parse_multi_statement_print_and_exit():
    ir = parse('print("Hi")\nexit(3)\n', filename="multi.core")
    assert [s["node"] for s in ir["body"]] == ["PrintStmt", "ExitStmt"]
    assert ir["body"][1]["span"] == {"file": "multi.core", "line": 2, "col": 1}


def test_parse_assignment_and_operator_precedence():
    ir = parse("x = 2 + 3 * 4\nexit(x)\n", filename="arith.core")
    assign = ir["body"][0]
    assert assign["node"] == "AssignStmt"
    assert assign["name"] == "x"
    # 2 + (3 * 4)
    val = assign["value"]
    assert val["node"] == "BinOp"
    assert val["op"] == "+"
    assert val["left"]["node"] == "IntLit"
    assert val["left"]["value"] == 2
    assert val["right"]["node"] == "BinOp"
    assert val["right"]["op"] == "*"
    assert val["right"]["left"]["value"] == 3
    assert val["right"]["right"]["value"] == 4

    exit_stmt = ir["body"][1]
    assert exit_stmt["node"] == "ExitStmt"
    assert exit_stmt["code"]["node"] == "VarRef"
    assert exit_stmt["code"]["name"] == "x"


def test_parse_parentheses_and_unary_minus_on_var():
    ir = parse("a = (2 + 3) * 4\nb = -a\nexit(b)\n", filename="paren.core")
    a_val = ir["body"][0]["value"]
    assert a_val["node"] == "BinOp"
    assert a_val["op"] == "*"
    assert a_val["left"]["op"] == "+"

    b_val = ir["body"][1]["value"]
    assert b_val["node"] == "UnaryOp"
    assert b_val["op"] == "-"
    assert b_val["operand"]["node"] == "VarRef"
    assert b_val["operand"]["name"] == "a"


def test_parse_if_else_and_loop():
    src = (
        "x = 0\n"
        "if x == 0 {\n"
        "    x = 1\n"
        "} else {\n"
        "    x = 2\n"
        "}\n"
        "loop x < 5 {\n"
        "    x = x + 1\n"
        "}\n"
        "exit(x)\n"
    )
    ir = parse(src, filename="flow.core")
    assert [s["node"] for s in ir["body"]] == ["AssignStmt", "IfStmt", "LoopStmt", "ExitStmt"]
    if_stmt = ir["body"][1]
    assert if_stmt["cond"]["node"] == "CmpOp"
    assert if_stmt["cond"]["op"] == "=="
    assert len(if_stmt["then_body"]) == 1
    assert len(if_stmt["else_body"]) == 1

    loop_stmt = ir["body"][2]
    assert loop_stmt["cond"]["op"] == "<"
    assert len(loop_stmt["body"]) == 1


def test_parse_rejects_if_without_braces():
    with pytest.raises(ParseError):
        parse("if 1 == 1 exit(1)\n", filename="bad.core")


def test_parse_fn_def_and_call_expr():
    src = "fn add(a, b) {\n  return a + b\n}\nexit(add(19, 23))\n"
    ir = parse(src, filename="fn.core")
    assert len(ir["functions"]) == 1
    fn = ir["functions"][0]
    assert fn["node"] == "FnDef"
    assert fn["name"] == "add"
    assert [p["name"] for p in fn["params"]] == ["a", "b"]
    assert fn["body"][0]["node"] == "ReturnStmt"

    call = ir["body"][0]["code"]
    assert call["node"] == "CallExpr"
    assert call["callee"] == "add"
    assert len(call["args"]) == 2


def test_parse_inline_core1_fn_with_clobbers():
    src = (
        "@arch(x86_64)\n"
        "core1 fn fast_add(a: i64, b: i64) -> i64 clobbers(rax) {\n"
        "  rax = rdi\n"
        "  rax += rsi\n"
        "  ret\n"
        "}\n"
        "exit(fast_add(1, 2))\n"
    )
    ir = parse(src, filename="inline.core")
    fn = ir["functions"][0]
    assert fn["node"] == "Core1FnDef"
    assert fn["arch"] == "x86_64"
    assert fn["clobbers"] == ["rax"]
    assert [i["node"] for i in fn["instructions"]] == ["MovReg", "AddReg", "Ret"]


def test_parse_table_decl_and_column_access():
    src = (
        "table sensors[10] {\n"
        "  temp: i64\n"
        "  limit: i64\n"
        "}\n"
        "sensors.temp[0] = 42\n"
        "exit(sensors.temp[0])\n"
    )
    ir = parse(src, filename="tbl.core")
    assert [s["node"] for s in ir["body"]] == ["TableDecl", "FieldStore", "ExitStmt"]
    tbl = ir["body"][0]
    assert tbl["name"] == "sensors"
    assert tbl["rows"] == 10
    assert tbl["fields"] == [{"name": "temp", "type": "i64"}, {"name": "limit", "type": "i64"}]
    assert ir["body"][1]["table"] == "sensors"
    assert ir["body"][1]["field"] == "temp"
    assert ir["body"][2]["code"]["node"] == "FieldLoad"


def test_parse_no_alloc_contract_on_fn():
    src = "@no_alloc\nfn inc(x: i64) -> i64 {\n  return x + 1\n}\nexit(inc(41))\n"
    ir = parse(src, filename="contract.core")
    fn = ir["functions"][0]
    assert fn["node"] == "FnDef"
    assert "@no_alloc" in fn["tags"]


def test_parse_table_count_and_sum_pipelines():
    src = (
        "table s[16] {\n"
        "  temp: i64\n"
        "  limit: i64\n"
        "}\n"
        "a = s.count(temp > limit)\n"
        "b = s.sum(temp)\n"
        "exit(a + b)\n"
    )
    ir = parse(src, filename="pipe.core")
    c_expr = ir["body"][1]["value"]
    assert c_expr["node"] == "TableCount"
    assert c_expr["table"] == "s"
    assert c_expr["left_field"] == "temp"
    assert c_expr["op"] == ">"
    assert c_expr["right_field"] == "limit"

    s_expr = ir["body"][2]["value"]
    assert s_expr["node"] == "TableSum"
    assert s_expr["table"] == "s"
    assert s_expr["field"] == "temp"


def test_parse_else_if_and_or_and_match_case():
    src = (
        "x = 2\n"
        "if x > 0 and x < 5 or x == 10 {\n"
        "  x = 1\n"
        "} else if x == 20 {\n"
        "  x = 2\n"
        "} else {\n"
        "  x = 3\n"
        "}\n"
        "match x {\n"
        "  case 1 { exit(10) }\n"
        "  case 2 { exit(20) }\n"
        "  else { exit(30) }\n"
        "}\n"
    )
    ir = parse(src, filename="control.core")
    if_stmt = ir["body"][1]
    assert if_stmt["cond"]["node"] == "BoolOp"
    assert if_stmt["cond"]["op"] == "or"
    assert if_stmt["cond"]["left"]["op"] == "and"
    assert if_stmt["else_body"][0]["node"] == "IfStmt"

    match_stmt = ir["body"][2]
    assert match_stmt["node"] == "MatchStmt"
    assert len(match_stmt["cases"]) == 2
    assert len(match_stmt["else_body"]) == 1


def test_parse_typed_assign_float_and_bool_literals():
    src = "a: u8 = 5\nb: bool = true\nc: f64 = 3.5\nif b and c > 2.0 { exit(a) }\n"
    ir = parse(src, filename="types.core")
    assert ir["body"][0]["type"] == "u8"
    assert ir["body"][1]["type"] == "bool"
    assert ir["body"][1]["value"]["node"] == "BoolLit"
    assert ir["body"][1]["value"]["value"] is True
    assert ir["body"][2]["type"] == "f64"
    assert ir["body"][2]["value"]["node"] == "FloatLit"
    assert ir["body"][2]["value"]["value"] == 3.5


@pytest.mark.parametrize(
    "bad_src",
    [
        "",
        "   \n# only comment\n",
        "exit()",
        "exit(42",
        "exit 42)",
        "unknown(42)",
        "exit(1 + )",
        "exit(42) exit(1)",
    ],
)
def test_parse_rejects_invalid_syntax(bad_src: str):
    with pytest.raises(ParseError) as exc:
        parse(bad_src, filename="bad.core")
    assert exc.value.span is not None
    assert exc.value.span.file == "bad.core"
    assert exc.value.span.line >= 1
    assert exc.value.span.col >= 1
