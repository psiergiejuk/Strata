"""Semantic layer-boundary enforcement tests (Forbidden Scope & no-shortcut rules).

Ensures that no layer leaks nodes, registers, target annotations, or machine
bytes across its canonical architectural boundary.
"""

from __future__ import annotations

import copy

import pytest

from strata.ir.span import LayerBoundaryError
from strata.ir.validator import validate_ir
from strata.passes import core1_to_core0, core2_to_core1, core3_to_core2, core4_to_core3


def test_layer_mismatch_rejected(sample_core4_exit42):
    # Feeding Core 4 IR where Core 3 is expected must fail boundary check
    with pytest.raises(LayerBoundaryError):
        validate_ir(sample_core4_exit42, "core3")


def test_no_shortcut_core4_cannot_contain_core2_nodes(sample_core4_exit42):
    bad = copy.deepcopy(sample_core4_exit42)
    bad["body"][0]["node"] = "SysExit"
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core4")


def test_core3_cannot_contain_core1_instructions(sample_core3_exit42):
    bad = copy.deepcopy(sample_core3_exit42)
    bad["body"].append(
        {
            "node": "Syscall",
            "layer": "core3",
            "span": {"file": "main.core", "line": 1, "col": 1},
            "tags": [],
        }
    )
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core3")


def test_core2_forbids_target_arch_attribute(sample_core2_exit42):
    # Core 2 is the portable hardware anchor: no @arch / CPU target metadata allowed
    bad = copy.deepcopy(sample_core2_exit42)
    bad["arch"] = "x86_64"
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core2")


def test_core2_forbids_cpu_register_names_and_instructions(sample_core2_exit42):
    bad_inst = copy.deepcopy(sample_core2_exit42)
    bad_inst["body"].append(
        {
            "node": "MovImm",
            "layer": "core2",
            "dst": "rax",
            "value": 60,
            "span": {"file": "main.core", "line": 1, "col": 1},
            "tags": [],
        }
    )
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_inst, "core2")

    bad_reg_field = copy.deepcopy(sample_core2_exit42)
    bad_reg_field["body"][0]["dst"] = "rax"
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_reg_field, "core2")


def test_core2_forbids_unlowered_core4_nodes(sample_core2_exit42):
    bad = copy.deepcopy(sample_core2_exit42)
    bad["body"][0]["node"] = "ExitStmt"
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core2")


def test_core1_forbids_high_level_nodes_and_raw_bytes(sample_core1_exit42):
    bad_high = copy.deepcopy(sample_core1_exit42)
    bad_high["instructions"].append(
        {
            "node": "ExitStmt",
            "layer": "core1",
            "span": {"file": "main.core", "line": 1, "col": 1},
            "tags": [],
        }
    )
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_high, "core1")

    bad_raw = copy.deepcopy(sample_core1_exit42)
    bad_raw["instructions"][0]["bytes"] = "b83c000000"
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_raw, "core1")


def test_core1_validates_target_registers(sample_core1_exit42):
    bad_reg = copy.deepcopy(sample_core1_exit42)
    bad_reg["instructions"][0]["dst"] = "x0"  # ARM64 register inside x86_64 module
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_reg, "core1")


def test_core0_forbids_language_level_nodes():
    bad_core0 = {
        "node": "MachineCode",
        "layer": "core0",
        "arch": "x86_64",
        "span": {"file": "main.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "instructions": [
            {
                "node": "SysExit",
                "layer": "core0",
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": [],
            }
        ],
    }
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_core0, "core0")


def test_core0_forbids_elf_headers_in_machine_code():
    # Packaging into ELF64 is a separate emitter stage, not Core 0
    bad_core0 = {
        "node": "MachineCode",
        "layer": "core0",
        "arch": "x86_64",
        "span": {"file": "main.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "instructions": [
            {
                "node": "EncodedInst",
                "layer": "core0",
                "bytes": "7f454c46",  # \x7fELF magic must never appear as a Core 0 instruction
                "mnemonic": "elf_header",
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": [],
            }
        ],
    }
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_core0, "core0")


def test_passes_reject_wrong_input_layer(
    sample_core4_exit42,
    sample_core3_exit42,
    sample_core2_exit42,
    sample_core1_exit42,
):
    # Each pass must strictly accept only IR[N] and refuse skipped layers
    with pytest.raises(LayerBoundaryError):
        core4_to_core3.lower(sample_core3_exit42)
    with pytest.raises(LayerBoundaryError):
        core3_to_core2.lower(sample_core4_exit42)
    with pytest.raises(LayerBoundaryError):
        core2_to_core1.lower(sample_core4_exit42)
    with pytest.raises(LayerBoundaryError):
        core1_to_core0.lower(sample_core2_exit42)


def test_core4_forbids_core2_sys_write_and_slice_const():
    bad = {
        "node": "Program",
        "layer": "core4",
        "span": {"file": "hello.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "SysWrite",
                "layer": "core4",
                "fd": 1,
                "span": {"file": "hello.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "slice": {
                    "node": "SliceConst",
                    "layer": "core4",
                    "type": "[]u8",
                    "data": "hi\n",
                    "len": 3,
                    "span": {"file": "hello.core", "line": 1, "col": 7},
                    "tags": ["@readonly"],
                },
            }
        ],
    }
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core4")


def test_core2_forbids_rodata_section_and_mov_sym(sample_core2_exit42):
    bad = copy.deepcopy(sample_core2_exit42)
    bad["rodata"] = [{"label": ".rodata.0", "bytes": "6869", "span": {"file": "a.core", "line": 1, "col": 1}}]
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core2")


def test_core1_validates_mov_sym_register_and_symbol():
    bad_reg = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": {"file": "hello.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "rodata": [{"label": ".rodata.0", "bytes": "6869", "span": {"file": "hello.core", "line": 1, "col": 7}}],
        "instructions": [
            {
                "node": "MovSym",
                "layer": "core1",
                "dst": "x1",  # ARM64 register forbidden in x86_64
                "symbol": ".rodata.0",
                "span": {"file": "hello.core", "line": 1, "col": 7},
                "tags": ["@no_alloc"],
            }
        ],
    }
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_reg, "core1")

    bad_sym = copy.deepcopy(bad_reg)
    bad_sym["instructions"][0]["dst"] = "rsi"
    bad_sym["instructions"][0]["symbol"] = ".rodata.missing"
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_sym, "core1")


def test_core4_forbids_core2_var_store():
    bad = {
        "node": "Program",
        "layer": "core4",
        "span": {"file": "arith.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "body": [
            {
                "node": "VarStore",
                "layer": "core4",
                "name": "x",
                "type": "i64",
                "span": {"file": "arith.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
                "value": {
                    "node": "IntLit",
                    "layer": "core4",
                    "type": "i64",
                    "value": 1,
                    "span": {"file": "arith.core", "line": 1, "col": 5},
                    "tags": [],
                },
            }
        ],
    }
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core4")


def test_core2_forbids_core1_arithmetic_ops(sample_core2_exit42):
    bad = copy.deepcopy(sample_core2_exit42)
    bad["body"].append(
        {
            "node": "AddReg",
            "layer": "core2",
            "dst": "r8",
            "src": "r9",
            "span": {"file": "arith.core", "line": 1, "col": 1},
            "tags": [],
        }
    )
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core2")


def test_core1_validates_registers_on_arithmetic_ops():
    bad = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": {"file": "arith.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "instructions": [
            {
                "node": "AddReg",
                "layer": "core1",
                "dst": "r8",
                "src": "sp",  # invalid x86_64 64-bit register name
                "span": {"file": "arith.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
            }
        ],
    }
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core1")


def test_core2_forbids_core1_labels_and_jumps(sample_core2_exit42):
    bad = copy.deepcopy(sample_core2_exit42)
    bad["body"].append(
        {
            "node": "Jmp",
            "layer": "core2",
            "target": ".L_end",
            "span": {"file": "flow.core", "line": 1, "col": 1},
            "tags": [],
        }
    )
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad, "core2")


def test_core1_forbids_unlowered_if_and_undefined_jump_target():
    span = {"file": "flow.core", "line": 1, "col": 1}
    bad_if = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": span,
        "tags": ["@no_alloc"],
        "instructions": [
            {"node": "IfStmt", "layer": "core1", "span": span, "tags": []}
        ],
    }
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_if, "core1")

    bad_jmp = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": span,
        "tags": ["@no_alloc"],
        "instructions": [
            {"node": "Jmp", "layer": "core1", "target": ".L_missing", "span": span, "tags": ["@no_alloc"]}
        ],
    }
    with pytest.raises(LayerBoundaryError):
        validate_ir(bad_jmp, "core1")


def test_core1_clobbers_validator_rejects_undeclared_register_write():
    from strata.pipeline import compile_all_layers

    # Writes to r8 without declaring r8 in clobbers(...)
    bad_src = (
        "@arch(x86_64)\n"
        "core1 fn bad_asm(a: i64) -> i64 clobbers(rax) {\n"
        "  r8 = rdi\n"
        "  rax = r8\n"
        "  ret\n"
        "}\n"
        "exit(bad_asm(1))\n"
    )
    with pytest.raises(LayerBoundaryError, match="r8"):
        compile_all_layers(bad_src, filename="bad_clobber.core")


def test_no_alloc_contract_rejects_table_allocation_inside_fn():
    from strata.ir.span import ContractError
    from strata.pipeline import compile_all_layers

    bad_src = (
        "@no_alloc\n"
        "fn leaky(n: i64) -> i64 {\n"
        "  table tmp[10] {\n"
        "    v: i64\n"
        "  }\n"
        "  return n\n"
        "}\n"
        "exit(leaky(1))\n"
    )
    with pytest.raises(ContractError, match="@no_alloc"):
        compile_all_layers(bad_src, filename="bad_alloc.core")
