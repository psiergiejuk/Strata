from __future__ import annotations

import copy

import pytest

from strata.ir.span import TypeCheckError
from strata.ir.validator import validate_ir
from strata.passes.core4_to_core3 import lower


def test_core4_to_core3_preserves_structure_spans_and_tags(sample_core4_exit42, sample_core3_exit42):
    original = copy.deepcopy(sample_core4_exit42)
    out = lower(sample_core4_exit42)

    assert out == sample_core3_exit42
    validate_ir(out, "core3")
    # Input IR must not be mutated in place
    assert sample_core4_exit42 == original


def test_core4_to_core3_lowers_print_stmt():
    core4 = {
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
    out = lower(core4)
    validate_ir(out, "core3")
    assert out["body"][0]["node"] == "PrintStmt"
    assert out["body"][0]["layer"] == "core3"
    assert out["body"][0]["value"]["type"] == "[]u8"
    assert out["body"][0]["value"]["value"] == "Hello, STRATA!"


def test_core4_to_core3_infers_types_for_variables_and_arithmetic():
    core4 = {
        "node": "Program",
        "layer": "core4",
        "span": {"file": "arith.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "AssignStmt",
                "layer": "core4",
                "name": "x",
                "span": {"file": "arith.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "value": {
                    "node": "BinOp",
                    "layer": "core4",
                    "op": "+",
                    "left": {"node": "IntLit", "layer": "core4", "type": "i64", "value": 2, "span": {"file": "arith.core", "line": 1, "col": 5}, "tags": []},
                    "right": {"node": "IntLit", "layer": "core4", "type": "i64", "value": 3, "span": {"file": "arith.core", "line": 1, "col": 9}, "tags": []},
                    "span": {"file": "arith.core", "line": 1, "col": 7},
                    "tags": [],
                },
            },
            {
                "node": "ExitStmt",
                "layer": "core4",
                "span": {"file": "arith.core", "line": 2, "col": 1},
                "tags": ["@no_alloc"],
                "code": {"node": "VarRef", "layer": "core4", "name": "x", "span": {"file": "arith.core", "line": 2, "col": 6}, "tags": []},
            },
        ],
    }
    out = lower(core4)
    validate_ir(out, "core3")
    assert out["body"][0]["type"] == "i64"
    assert out["body"][0]["value"]["type"] == "i64"
    assert out["body"][1]["code"]["type"] == "i64"


def test_core4_to_core3_rejects_undefined_variable():
    core4 = {
        "node": "Program",
        "layer": "core4",
        "span": {"file": "bad.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "ExitStmt",
                "layer": "core4",
                "span": {"file": "bad.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "code": {"node": "VarRef", "layer": "core4", "name": "missing", "span": {"file": "bad.core", "line": 1, "col": 6}, "tags": []},
            }
        ],
    }
    with pytest.raises(TypeCheckError, match="missing") as exc:
        lower(core4)
    assert exc.value.span is not None
    assert exc.value.span.line == 1
    assert exc.value.span.col == 6


def test_core4_to_core3_rejects_undefined_function_and_arity_mismatch():
    from strata.frontend.parser import parse

    with pytest.raises(TypeCheckError, match="nope"):
        lower(parse("exit(nope(1))\n", filename="bad_fn.core"))

    with pytest.raises(TypeCheckError, match="2"):
        lower(parse("fn add(a, b) {\n  return a + b\n}\nexit(add(1))\n", filename="bad_arity.core"))
