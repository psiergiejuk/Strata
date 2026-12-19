from __future__ import annotations

import copy
from typing import Any

from strata.ir.nodes import FLOAT_TYPES, INT_TYPES, SCALAR_TYPES, copy_span, copy_tags
from strata.ir.span import ContractError, Span, TypeCheckError
from strata.ir.validator import validate_ir


def _lower_expr(
    expr: dict[str, Any],
    env: dict[str, str],
    fn_sigs: dict[str, tuple[list[str], str]],
    tables: dict[str, dict[str, str]],
) -> dict[str, Any]:
    kind = expr["node"]
    if kind in ("IntLit", "StrLit", "FloatLit", "BoolLit"):
        return {
            "node": kind,
            "layer": "core3",
            "type": expr["type"],
            "value": expr["value"],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "VarRef":
        name = expr["name"]
        if name not in env:
            raise TypeCheckError(
                f"Undefined variable '{name}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "VarRef",
            "layer": "core3",
            "name": name,
            "type": env[name],
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "FieldLoad":
        tname = expr["table"]
        fname = expr["field"]
        if tname not in tables:
            raise TypeCheckError(
                f"Undefined table '{tname}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        if fname not in tables[tname]:
            raise TypeCheckError(
                f"Table '{tname}' has no column '{fname}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        idx = _lower_expr(expr["index"], env, fn_sigs, tables)
        return {
            "node": "FieldLoad",
            "layer": "core3",
            "table": tname,
            "field": fname,
            "type": tables[tname][fname],
            "index": idx,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "TableCount":
        tname = expr["table"]
        lf, rf = expr["left_field"], expr["right_field"]
        if tname not in tables or lf not in tables[tname] or rf not in tables[tname]:
            raise TypeCheckError(
                f"Invalid table.count() columns '{tname}.{lf}', '{tname}.{rf}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "TableCount",
            "layer": "core3",
            "table": tname,
            "left_field": lf,
            "op": expr["op"],
            "right_field": rf,
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "TableSum":
        tname = expr["table"]
        fn = expr["field"]
        if tname not in tables or fn not in tables[tname]:
            raise TypeCheckError(
                f"Invalid table.sum() column '{tname}.{fn}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "TableSum",
            "layer": "core3",
            "table": tname,
            "field": fn,
            "type": "i64",
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "CallExpr":
        callee = expr["callee"]
        if callee not in fn_sigs:
            raise TypeCheckError(
                f"Undefined function '{callee}'",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        param_types, ret_type = fn_sigs[callee]
        if len(expr["args"]) != len(param_types):
            raise TypeCheckError(
                f"Function '{callee}' expects {len(param_types)} arguments, got {len(expr['args'])}",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        lowered_args = [_lower_expr(a, env, fn_sigs, tables) for a in expr["args"]]
        for arg, expected_t in zip(lowered_args, param_types):
            if arg["type"] != expected_t:
                raise TypeCheckError(
                    f"Argument type mismatch for '{callee}': expected {expected_t}, got {arg['type']}",
                    span=Span.from_dict(arg["span"]),
                    layer="core4",
                )
        return {
            "node": "CallExpr",
            "layer": "core3",
            "callee": callee,
            "type": ret_type,
            "args": lowered_args,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "UnaryOp":
        operand = _lower_expr(expr["operand"], env, fn_sigs, tables)
        if operand["type"] not in (INT_TYPES | FLOAT_TYPES):
            raise TypeCheckError(
                f"Unary '{expr['op']}' requires numeric operand, got {operand['type']}",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "UnaryOp",
            "layer": "core3",
            "op": expr["op"],
            "type": operand["type"],
            "operand": operand,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "BinOp":
        left = _lower_expr(expr["left"], env, fn_sigs, tables)
        right = _lower_expr(expr["right"], env, fn_sigs, tables)
        lt, rt = left["type"], right["type"]
        if lt in FLOAT_TYPES and rt in FLOAT_TYPES:
            res_type = "f64"
        elif lt in INT_TYPES and rt in INT_TYPES:
            res_type = "i64" if lt != rt else lt
        else:
            raise TypeCheckError(
                f"Binary '{expr['op']}' cannot mix types {lt} and {rt}",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "BinOp",
            "layer": "core3",
            "op": expr["op"],
            "type": res_type,
            "left": left,
            "right": right,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "BoolOp":
        left = _lower_expr(expr["left"], env, fn_sigs, tables)
        right = _lower_expr(expr["right"], env, fn_sigs, tables)
        return {
            "node": "BoolOp",
            "layer": "core3",
            "op": expr["op"],
            "type": "bool",
            "left": left,
            "right": right,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    if kind == "CmpOp":
        left = _lower_expr(expr["left"], env, fn_sigs, tables)
        right = _lower_expr(expr["right"], env, fn_sigs, tables)
        lt, rt = left["type"], right["type"]
        if lt in FLOAT_TYPES and rt in FLOAT_TYPES:
            op_type = "f64"
        elif lt in INT_TYPES and rt in INT_TYPES:
            op_type = "i64"
        else:
            raise TypeCheckError(
                f"Comparison '{expr['op']}' cannot compare {lt} and {rt}",
                span=Span.from_dict(expr["span"]),
                layer="core4",
            )
        return {
            "node": "CmpOp",
            "layer": "core3",
            "op": expr["op"],
            "type": "bool",
            "operand_type": op_type,
            "left": left,
            "right": right,
            "span": copy_span(expr["span"]),
            "tags": copy_tags(expr["tags"]),
        }
    raise ValueError(f"Unsupported Core 4 expression node: {kind}")


def _lower_stmt(
    stmt: dict[str, Any],
    env: dict[str, str],
    fn_sigs: dict[str, tuple[list[str], str]],
    tables: dict[str, dict[str, str]],
    *,
    forbid_alloc: bool = False,
) -> dict[str, Any]:
    kind = stmt["node"]
    if kind == "TableDecl":
        if forbid_alloc:
            raise ContractError(
                f"@no_alloc contract violated: cannot allocate table '{stmt['name']}'",
                span=Span.from_dict(stmt["span"]),
                layer="core3",
            )
        tables[stmt["name"]] = {f["name"]: f["type"] for f in stmt["fields"]}
        return {
            "node": "TableDecl",
            "layer": "core3",
            "name": stmt["name"],
            "rows": stmt["rows"],
            "fields": [{"name": f["name"], "type": f["type"]} for f in stmt["fields"]],
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "FieldStore":
        tname = stmt["table"]
        fname = stmt["field"]
        if tname not in tables or fname not in tables[tname]:
            raise TypeCheckError(
                f"Unknown table column '{tname}.{fname}'",
                span=Span.from_dict(stmt["span"]),
                layer="core4",
            )
        return {
            "node": "FieldStore",
            "layer": "core3",
            "table": tname,
            "field": fname,
            "index": _lower_expr(stmt["index"], env, fn_sigs, tables),
            "value": _lower_expr(stmt["value"], env, fn_sigs, tables),
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
        }
    if kind == "ExitStmt":
        code = _lower_expr(stmt["code"], env, fn_sigs, tables)
        if code["type"] not in INT_TYPES:
            raise TypeCheckError(
                f"exit() requires integer code, got {code['type']}",
                span=Span.from_dict(stmt["span"]),
                layer="core4",
            )
        return {
            "node": "ExitStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "code": code,
        }
    if kind == "ReturnStmt":
        val = _lower_expr(stmt["value"], env, fn_sigs, tables)
        return {
            "node": "ReturnStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": val,
        }
    if kind == "PrintStmt":
        return {
            "node": "PrintStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": _lower_expr(stmt["value"], env, fn_sigs, tables),
        }
    if kind == "AssignStmt":
        value = _lower_expr(stmt["value"], env, fn_sigs, tables)
        explicit = stmt.get("type")
        if explicit is not None:
            if explicit not in SCALAR_TYPES:
                raise TypeCheckError(
                    f"Unknown type annotation '{explicit}'",
                    span=Span.from_dict(stmt["span"]),
                    layer="core4",
                )
            if explicit in FLOAT_TYPES and value["type"] not in FLOAT_TYPES:
                raise TypeCheckError(
                    f"Cannot assign {value['type']} to '{stmt['name']}: {explicit}'",
                    span=Span.from_dict(stmt["span"]),
                    layer="core4",
                )
            if explicit == "bool" and value["type"] != "bool":
                raise TypeCheckError(
                    f"Cannot assign {value['type']} to '{stmt['name']}: bool'",
                    span=Span.from_dict(stmt["span"]),
                    layer="core4",
                )
            inferred_type = explicit
        else:
            inferred_type = env.get(stmt["name"], value["type"])
        env[stmt["name"]] = inferred_type
        return {
            "node": "AssignStmt",
            "layer": "core3",
            "name": stmt["name"],
            "type": inferred_type,
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "value": value,
        }
    if kind == "MatchStmt":
        # Desugar Core 4 `match` into a canonical Core 3 IfStmt chain
        subj = _lower_expr(stmt["subject"], env, fn_sigs, tables)
        else_env = dict(env)
        cur_else = [_lower_stmt(s, else_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in stmt["else_body"]]
        for case in reversed(stmt["cases"]):
            c_val = _lower_expr(case["value"], env, fn_sigs, tables)
            c_env = dict(env)
            c_body = [_lower_stmt(s, c_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in case["body"]]
            c_span = copy_span(case["span"])
            cur_else = [
                {
                    "node": "IfStmt",
                    "layer": "core3",
                    "span": c_span,
                    "tags": copy_tags(stmt["tags"]),
                    "cond": {
                        "node": "CmpOp",
                        "layer": "core3",
                        "op": "==",
                        "type": "bool",
                        "left": copy.deepcopy(subj),
                        "right": c_val,
                        "span": copy_span(c_span),
                        "tags": [],
                    },
                    "then_body": c_body,
                    "else_body": cur_else,
                }
            ]
        return cur_else[0] if cur_else else {
            "node": "IfStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "cond": {
                "node": "CmpOp",
                "layer": "core3",
                "op": "==",
                "type": "bool",
                "left": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 0, "span": copy_span(stmt["span"]), "tags": []},
                "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 1, "span": copy_span(stmt["span"]), "tags": []},
                "span": copy_span(stmt["span"]),
                "tags": [],
            },
            "then_body": [],
            "else_body": [],
        }
    if kind == "IfStmt":
        cond = _lower_expr(stmt["cond"], env, fn_sigs, tables)
        then_env = dict(env)
        then_body = [_lower_stmt(s, then_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in stmt["then_body"]]
        else_env = dict(env)
        else_body = [_lower_stmt(s, else_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in stmt["else_body"]]
        return {
            "node": "IfStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "cond": cond,
            "then_body": then_body,
            "else_body": else_body,
        }
    if kind == "LoopStmt":
        cond = _lower_expr(stmt["cond"], env, fn_sigs, tables)
        loop_env = dict(env)
        body = [_lower_stmt(s, loop_env, fn_sigs, tables, forbid_alloc=forbid_alloc) for s in stmt["body"]]
        return {
            "node": "LoopStmt",
            "layer": "core3",
            "span": copy_span(stmt["span"]),
            "tags": copy_tags(stmt["tags"]),
            "cond": cond,
            "body": body,
        }
    raise ValueError(f"Unsupported Core 4 statement node: {kind}")


def lower(ir: dict[str, Any]) -> dict[str, Any]:
    """Lower Core 4 IR to Core 3 IR with static type inference and call checking."""
    validate_ir(ir, "core4")
    fn_sigs: dict[str, tuple[list[str], str]] = {}
    for fn in ir.get("functions", []):
        fn_sigs[fn["name"]] = ([p["type"] for p in fn["params"]], fn["return_type"])

    lowered_fns: list[dict[str, Any]] = []
    for fn in ir.get("functions", []):
        if fn["node"] == "FnDef":
            fn_env = {p["name"]: p["type"] for p in fn["params"]}
            fn_tables: dict[str, dict[str, str]] = {}
            forbid = bool(fn.get("explicit_no_alloc", False))
            lowered_fns.append(
                {
                    "node": "FnDef",
                    "layer": "core3",
                    "name": fn["name"],
                    "params": [{"name": p["name"], "type": p["type"]} for p in fn["params"]],
                    "return_type": fn["return_type"],
                    "span": copy_span(fn["span"]),
                    "tags": copy_tags(fn["tags"]),
                    "body": [_lower_stmt(s, fn_env, fn_sigs, fn_tables, forbid_alloc=forbid) for s in fn["body"]],
                }
            )
        elif fn["node"] == "Core1FnDef":
            fn_copy = copy.deepcopy(fn)
            fn_copy["layer"] = "core3"
            lowered_fns.append(fn_copy)

    env: dict[str, str] = {}
    top_tables: dict[str, dict[str, str]] = {}
    out: dict[str, Any] = {
        "node": "Program",
        "layer": "core3",
        "span": copy_span(ir["span"]),
        "tags": copy_tags(ir["tags"]),
        "body": [_lower_stmt(stmt, env, fn_sigs, top_tables) for stmt in ir["body"]],
    }
    if lowered_fns:
        out["functions"] = lowered_fns
    validate_ir(out, "core3")
    return out
