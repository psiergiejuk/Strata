from __future__ import annotations

import copy

from strata.ir.validator import validate_ir
from strata.passes.core3_to_core2 import lower


def test_core3_to_core2_lowers_exit_stmt_to_sys_exit(sample_core3_exit42, sample_core2_exit42):
    original = copy.deepcopy(sample_core3_exit42)
    out = lower(sample_core3_exit42)

    assert out == sample_core2_exit42
    validate_ir(out, "core2")
    assert out["body"][0]["span"] == sample_core3_exit42["body"][0]["span"]
    assert out["body"][0]["tags"] == ["@no_alloc"]
    assert sample_core3_exit42 == original


def test_core3_to_core2_lowers_print_to_sys_write_slice_and_implicit_exit():
    core3 = {
        "node": "Program",
        "layer": "core3",
        "span": {"file": "hello.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "PrintStmt",
                "layer": "core3",
                "span": {"file": "hello.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "value": {
                    "node": "StrLit",
                    "layer": "core3",
                    "type": "[]u8",
                    "value": "Hello, STRATA!",
                    "span": {"file": "hello.core", "line": 1, "col": 7},
                    "tags": [],
                },
            }
        ],
    }
    out = lower(core3)
    validate_ir(out, "core2")
    assert [s["node"] for s in out["body"]] == ["SysWrite", "SysExit"]

    write_stmt = out["body"][0]
    assert write_stmt["fd"] == 1
    assert write_stmt["tags"] == ["@no_alloc", "@readonly"]
    assert write_stmt["slice"] == {
        "node": "SliceConst",
        "layer": "core2",
        "type": "[]u8",
        "data": "Hello, STRATA!\n",
        "len": 15,
        "span": {"file": "hello.core", "line": 1, "col": 7},
        "tags": ["@readonly"],
    }
    assert out["body"][1]["code"]["value"] == 0


def test_core3_to_core2_lowers_assign_and_var_ref_to_var_store_and_load():
    core3 = {
        "node": "Program",
        "layer": "core3",
        "span": {"file": "arith.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "AssignStmt",
                "layer": "core3",
                "name": "x",
                "type": "i64",
                "span": {"file": "arith.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "value": {
                    "node": "BinOp",
                    "layer": "core3",
                    "op": "*",
                    "type": "i64",
                    "left": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 3, "span": {"file": "arith.core", "line": 1, "col": 5}, "tags": []},
                    "right": {"node": "IntLit", "layer": "core3", "type": "i64", "value": 4, "span": {"file": "arith.core", "line": 1, "col": 9}, "tags": []},
                    "span": {"file": "arith.core", "line": 1, "col": 7},
                    "tags": [],
                },
            },
            {
                "node": "ExitStmt",
                "layer": "core3",
                "span": {"file": "arith.core", "line": 2, "col": 1},
                "tags": ["@no_alloc"],
                "code": {"node": "VarRef", "layer": "core3", "name": "x", "type": "i64", "span": {"file": "arith.core", "line": 2, "col": 6}, "tags": []},
            },
        ],
    }
    out = lower(core3)
    validate_ir(out, "core2")
    assert [s["node"] for s in out["body"]] == ["VarStore", "SysExit"]
    assert out["body"][0]["name"] == "x"
    assert out["body"][0]["type"] == "i64"
    assert out["body"][0]["value"]["node"] == "BinOp"
    assert out["body"][1]["code"]["node"] == "VarLoad"
    assert out["body"][1]["code"]["name"] == "x"


def test_core3_to_core2_activates_scoped_arena_and_soa_offsets():
    from strata.frontend.parser import parse
    from strata.passes import core4_to_core3

    src = (
        "table sensors[10] {\n"
        "  temp: i64\n"
        "  limit: i64\n"
        "}\n"
        "sensors.temp[2] = 50\n"
        "sensors.limit[2] = 40\n"
        "exit(sensors.limit[2])\n"
    )
    c3 = core4_to_core3.lower(parse(src, filename="soa.core"))
    c2 = lower(c3)
    validate_ir(c2, "core2")

    nodes = [s["node"] for s in c2["body"]]
    # Scoped arena: ArenaAlloc at start, exit expr hoisted to VarStore before ArenaFree (no UAF)
    assert nodes == ["ArenaAlloc", "SoAStore", "SoAStore", "VarStore", "ArenaFree", "SysExit"]
    alloc = c2["body"][0]
    assert alloc["layout"] == "SoA"
    assert alloc["total_bytes"] == 10 * 2 * 8  # 160 bytes
    # temp is column 0 -> offset 0; limit is column 1 -> offset 10 * 8 = 80
    assert c2["body"][1]["col_offset"] == 0
    assert c2["body"][2]["col_offset"] == 80
