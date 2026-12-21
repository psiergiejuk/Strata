from __future__ import annotations

import copy

import pytest

from strata.ir.span import LayerBoundaryError
from strata.ir.validator import validate_ir
from strata.passes.core2_to_core1 import lower


def test_core2_to_core1_lowers_sys_exit_to_x86_64_syscall(sample_core2_exit42, sample_core1_exit42):
    original = copy.deepcopy(sample_core2_exit42)
    out = lower(sample_core2_exit42, arch="x86_64")

    assert out == sample_core1_exit42
    validate_ir(out, "core1")
    # Spans must trace back to the original source file & line
    assert all(inst["span"]["file"] == "main.core" for inst in out["instructions"])
    assert sample_core2_exit42 == original


def test_core2_to_core1_defaults_to_x86_64(sample_core2_exit42, sample_core1_exit42):
    out = lower(sample_core2_exit42)
    assert out == sample_core1_exit42


def test_core2_to_core1_rejects_unsupported_arch(sample_core2_exit42):
    with pytest.raises(LayerBoundaryError, match="arm64") as exc:
        lower(sample_core2_exit42, arch="arm64")
    assert exc.value.layer == "core1"


def test_core2_to_core1_lowers_sys_write_to_rodata_and_linux_write_syscall():
    core2 = {
        "node": "Program",
        "layer": "core2",
        "span": {"file": "hello.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "SysWrite",
                "layer": "core2",
                "fd": 1,
                "span": {"file": "hello.core", "line": 1, "col": 1},
                "tags": ["@no_alloc", "@readonly"],
                "slice": {
                    "node": "SliceConst",
                    "layer": "core2",
                    "type": "[]u8",
                    "data": "Hello, STRATA!\n",
                    "len": 15,
                    "span": {"file": "hello.core", "line": 1, "col": 7},
                    "tags": ["@readonly"],
                },
            },
            {
                "node": "SysExit",
                "layer": "core2",
                "span": {"file": "hello.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "code": {
                    "node": "IntConst",
                    "layer": "core2",
                    "type": "i64",
                    "value": 0,
                    "span": {"file": "hello.core", "line": 1, "col": 1},
                    "tags": [],
                },
            },
        ],
    }
    out = lower(core2, arch="x86_64")
    validate_ir(out, "core1")

    assert out["rodata"] == [
        {
            "label": ".rodata.0",
            "bytes": b"Hello, STRATA!\n".hex(),
            "span": {"file": "hello.core", "line": 1, "col": 7},
        }
    ]
    insts = out["instructions"]
    assert [(i["node"], i.get("dst"), i.get("value", i.get("symbol"))) for i in insts] == [
        ("MovImm", "rax", 1),
        ("MovImm", "rdi", 1),
        ("MovSym", "rsi", ".rodata.0"),
        ("MovImm", "rdx", 15),
        ("Syscall", None, None),
        ("MovImm", "rax", 60),
        ("MovImm", "rdi", 0),
        ("Syscall", None, None),
    ]


def test_core2_to_core1_linear_scan_reuses_dead_variable_registers():
    # 6 sequential non-overlapping variables (v0..v5) must succeed using <= 5 callee-saved regs
    span = {"file": "reuse.core", "line": 1, "col": 1}
    body = []
    for i in range(6):
        val_expr = (
            {"node": "IntConst", "layer": "core2", "type": "i64", "value": 1, "span": span, "tags": []}
            if i == 0
            else {
                "node": "BinOp",
                "layer": "core2",
                "op": "+",
                "type": "i64",
                "left": {"node": "VarLoad", "layer": "core2", "name": f"v{i - 1}", "type": "i64", "span": span, "tags": []},
                "right": {"node": "IntConst", "layer": "core2", "type": "i64", "value": 1, "span": span, "tags": []},
                "span": span,
                "tags": [],
            }
        )
        body.append(
            {
                "node": "VarStore",
                "layer": "core2",
                "name": f"v{i}",
                "type": "i64",
                "span": span,
                "tags": ["@no_alloc"],
                "value": val_expr,
            }
        )
    body.append(
        {
            "node": "SysExit",
            "layer": "core2",
            "span": span,
            "tags": ["@no_alloc"],
            "code": {"node": "VarLoad", "layer": "core2", "name": "v5", "type": "i64", "span": span, "tags": []},
        }
    )
    core2 = {"node": "Program", "layer": "core2", "span": span, "tags": ["@no_alloc"], "body": body}
    out = lower(core2, arch="x86_64")
    validate_ir(out, "core1")
    # Must contain AddReg/AddImm instructions and end with syscall
    assert any(inst["node"] in ("AddReg", "AddImm") for inst in out["instructions"])
    assert out["instructions"][-1]["node"] == "Syscall"


def test_core2_to_core1_lowers_loop_to_deterministic_labels_and_jumps():
    span = {"file": "loop.core", "line": 1, "col": 1}
    core2 = {
        "node": "Program",
        "layer": "core2",
        "span": span,
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "VarStore",
                "layer": "core2",
                "name": "i",
                "type": "i64",
                "span": span,
                "tags": ["@no_alloc"],
                "value": {"node": "IntConst", "layer": "core2", "type": "i64", "value": 0, "span": span, "tags": []},
            },
            {
                "node": "LoopStmt",
                "layer": "core2",
                "span": span,
                "tags": ["@no_alloc"],
                "cond": {
                    "node": "CmpOp",
                    "layer": "core2",
                    "op": "<",
                    "type": "bool",
                    "left": {"node": "VarLoad", "layer": "core2", "name": "i", "type": "i64", "span": span, "tags": []},
                    "right": {"node": "IntConst", "layer": "core2", "type": "i64", "value": 3, "span": span, "tags": []},
                    "span": span,
                    "tags": [],
                },
                "body": [
                    {
                        "node": "VarStore",
                        "layer": "core2",
                        "name": "i",
                        "type": "i64",
                        "span": span,
                        "tags": ["@no_alloc"],
                        "value": {
                            "node": "BinOp",
                            "layer": "core2",
                            "op": "+",
                            "type": "i64",
                            "left": {"node": "VarLoad", "layer": "core2", "name": "i", "type": "i64", "span": span, "tags": []},
                            "right": {"node": "IntConst", "layer": "core2", "type": "i64", "value": 1, "span": span, "tags": []},
                            "span": span,
                            "tags": [],
                        },
                    }
                ],
            },
            {
                "node": "SysExit",
                "layer": "core2",
                "span": span,
                "tags": ["@no_alloc"],
                "code": {"node": "VarLoad", "layer": "core2", "name": "i", "type": "i64", "span": span, "tags": []},
            },
        ],
    }
    out = lower(core2, arch="x86_64")
    validate_ir(out, "core1")
    nodes = [i["node"] for i in out["instructions"]]
    assert "Label" in nodes
    assert "CmpReg" in nodes
    assert "Jcc" in nodes
    assert "Jmp" in nodes
