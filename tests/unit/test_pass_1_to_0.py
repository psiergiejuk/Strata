from __future__ import annotations

import copy

from strata.ir.validator import validate_ir
from strata.passes.core1_to_core0 import lower


def test_core1_to_core0_encodes_x86_64_exit42(sample_core1_exit42):
    original = copy.deepcopy(sample_core1_exit42)
    out = lower(sample_core1_exit42)

    validate_ir(out, "core0")
    assert out["node"] == "MachineCode"
    assert out["layer"] == "core0"
    assert out["arch"] == "x86_64"

    insts = out["instructions"]
    assert len(insts) == 3
    # mov eax, 60 -> b8 3c 00 00 00
    assert insts[0]["bytes"] == "b83c000000"
    # mov edi, 42 -> bf 2a 00 00 00
    assert insts[1]["bytes"] == "bf2a000000"
    # syscall -> 0f 05
    assert insts[2]["bytes"] == "0f05"
    # Spans preserved all the way to Core 0
    assert insts[0]["span"] == {"file": "main.core", "line": 1, "col": 1}
    assert insts[1]["span"] == {"file": "main.core", "line": 1, "col": 6}
    assert sample_core1_exit42 == original


def test_core1_to_core0_encodes_64bit_immediate_with_movabs():
    core1 = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": {"file": "big.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "instructions": [
            {
                "node": "MovImm",
                "layer": "core1",
                "dst": "rdi",
                "value": -1,
                "span": {"file": "big.core", "line": 1, "col": 6},
                "tags": ["@no_alloc"],
            }
        ],
    }
    out = lower(core1)
    validate_ir(out, "core0")
    # movabs rdi, -1 -> 48 bf ff ff ff ff ff ff ff ff
    assert out["instructions"][0]["bytes"] == "48bfffffffffffffffff"


def test_core1_to_core0_encodes_lea_rip_relative_for_rodata():
    core1 = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": {"file": "hello.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "rodata": [
            {
                "label": ".rodata.0",
                "bytes": b"Hello, STRATA!\n".hex(),
                "span": {"file": "hello.core", "line": 1, "col": 7},
            }
        ],
        "instructions": [
            {"node": "MovImm", "layer": "core1", "dst": "rax", "value": 1, "span": {"file": "hello.core", "line": 1, "col": 1}, "tags": ["@no_alloc"]},
            {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 1, "span": {"file": "hello.core", "line": 1, "col": 1}, "tags": ["@no_alloc"]},
            {"node": "MovSym", "layer": "core1", "dst": "rsi", "symbol": ".rodata.0", "span": {"file": "hello.core", "line": 1, "col": 7}, "tags": ["@no_alloc"]},
            {"node": "MovImm", "layer": "core1", "dst": "rdx", "value": 15, "span": {"file": "hello.core", "line": 1, "col": 7}, "tags": ["@no_alloc"]},
            {"node": "Syscall", "layer": "core1", "span": {"file": "hello.core", "line": 1, "col": 1}, "tags": ["@no_alloc"]},
            {"node": "MovImm", "layer": "core1", "dst": "rax", "value": 60, "span": {"file": "hello.core", "line": 1, "col": 1}, "tags": ["@no_alloc"]},
            {"node": "MovImm", "layer": "core1", "dst": "rdi", "value": 0, "span": {"file": "hello.core", "line": 1, "col": 1}, "tags": ["@no_alloc"]},
            {"node": "Syscall", "layer": "core1", "span": {"file": "hello.core", "line": 1, "col": 1}, "tags": ["@no_alloc"]},
        ],
    }
    out = lower(core1)
    validate_ir(out, "core0")
    assert out["rodata"] == core1["rodata"]
    # After lea (7B): mov edx,15 (5B) + syscall (2B) + mov eax,60 (5B) + mov edi,0 (5B) + syscall (2B) = 19 bytes (0x13)
    # lea rsi, [rip + 0x13] -> 48 8d 35 13 00 00 00
    assert out["instructions"][2]["bytes"] == "488d3513000000"
    assert out["instructions"][2]["mnemonic"] == "lea rsi, [rip + 19]"


def test_core1_to_core0_encodes_arithmetic_instructions():
    span = {"file": "arith.core", "line": 1, "col": 1}
    core1 = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": span,
        "tags": ["@no_alloc"],
        "instructions": [
            {"node": "MovReg", "layer": "core1", "dst": "rdi", "src": "rbx", "span": span, "tags": ["@no_alloc"]},
            {"node": "AddReg", "layer": "core1", "dst": "rbx", "src": "r8", "span": span, "tags": ["@no_alloc"]},
            {"node": "SubReg", "layer": "core1", "dst": "rbx", "src": "r8", "span": span, "tags": ["@no_alloc"]},
            {"node": "MulReg", "layer": "core1", "dst": "r8", "src": "r9", "span": span, "tags": ["@no_alloc"]},
            {"node": "NegReg", "layer": "core1", "dst": "rbx", "span": span, "tags": ["@no_alloc"]},
            {"node": "Cqo", "layer": "core1", "span": span, "tags": ["@no_alloc"]},
            {"node": "IdivReg", "layer": "core1", "src": "r8", "span": span, "tags": ["@no_alloc"]},
        ],
    }
    out = lower(core1)
    validate_ir(out, "core0")
    hexes = [inst["bytes"] for inst in out["instructions"]]
    assert hexes == [
        "4889df",    # mov rdi, rbx
        "4c01c3",    # add rbx, r8
        "4c29c3",    # sub rbx, r8
        "4d0fafc1",  # imul r8, r9
        "48f7db",    # neg rbx
        "4899",      # cqo
        "49f7f8",    # idiv r8
    ]


def test_core1_to_core0_encodes_cmp_jcc_jmp_and_strips_labels():
    span = {"file": "flow.core", "line": 1, "col": 1}
    core1 = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": span,
        "tags": ["@no_alloc"],
        "instructions": [
            {"node": "Label", "layer": "core1", "name": ".L_start", "span": span, "tags": ["@no_alloc"]},
            {"node": "CmpReg", "layer": "core1", "left": "r8", "right": "r9", "span": span, "tags": ["@no_alloc"]},
            {"node": "Jcc", "layer": "core1", "cond": "jge", "target": ".L_end", "span": span, "tags": ["@no_alloc"]},
            {"node": "Jmp", "layer": "core1", "target": ".L_start", "span": span, "tags": ["@no_alloc"]},
            {"node": "Label", "layer": "core1", "name": ".L_end", "span": span, "tags": ["@no_alloc"]},
            {"node": "Syscall", "layer": "core1", "span": span, "tags": ["@no_alloc"]},
        ],
    }
    out = lower(core1)
    validate_ir(out, "core0")
    # Labels are removed on lowering to Core 0 (4 encoded instructions remain)
    hexes = [inst["bytes"] for inst in out["instructions"]]
    assert hexes == [
        "4d39c8",        # cmp r8, r9
        "0f8d05000000",  # jge +5 (skips 5-byte jmp)
        "e9f2ffffff",    # jmp -14 (back to offset 0)
        "0f05",          # syscall
    ]


def test_core1_to_core0_encodes_push_pop_call_and_ret():
    span = {"file": "fn.core", "line": 1, "col": 1}
    core1 = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": span,
        "tags": ["@no_alloc"],
        "instructions": [
            {"node": "Call", "layer": "core1", "target": ".L_fn_f", "span": span, "tags": ["@no_alloc"]},
            {"node": "Syscall", "layer": "core1", "span": span, "tags": ["@no_alloc"]},
            {"node": "Label", "layer": "core1", "name": ".L_fn_f", "span": span, "tags": ["@no_alloc"]},
            {"node": "PushReg", "layer": "core1", "reg": "rbp", "span": span, "tags": ["@no_alloc"]},
            {"node": "PushReg", "layer": "core1", "reg": "r12", "span": span, "tags": ["@no_alloc"]},
            {"node": "PopReg", "layer": "core1", "reg": "r12", "span": span, "tags": ["@no_alloc"]},
            {"node": "PopReg", "layer": "core1", "reg": "rbp", "span": span, "tags": ["@no_alloc"]},
            {"node": "Ret", "layer": "core1", "span": span, "tags": ["@no_alloc"]},
        ],
    }
    out = lower(core1)
    validate_ir(out, "core0")
    hexes = [inst["bytes"] for inst in out["instructions"]]
    assert hexes == [
        "e802000000",  # call +2 (skips 2-byte syscall)
        "0f05",        # syscall
        "55",          # push rbp
        "4154",        # push r12
        "415c",        # pop r12
        "5d",          # pop rbp
        "c3",          # ret
    ]


def test_core1_to_core0_encodes_shl_load_and_store_mem64():
    span = {"file": "soa.core", "line": 1, "col": 1}
    core1 = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": span,
        "tags": ["@no_alloc"],
        "instructions": [
            {"node": "ShlImm", "layer": "core1", "dst": "r8", "imm": 3, "span": span, "tags": ["@no_alloc"]},
            {"node": "StoreMem64", "layer": "core1", "addr": "r8", "src": "r9", "span": span, "tags": ["@no_alloc"]},
            {"node": "LoadMem64", "layer": "core1", "dst": "r10", "addr": "r8", "span": span, "tags": ["@no_alloc"]},
        ],
    }
    out = lower(core1)
    validate_ir(out, "core0")
    hexes = [inst["bytes"] for inst in out["instructions"]]
    assert hexes == [
        "49c1e003",  # shl r8, 3
        "4d8908",    # mov [r8], r9
        "4d8b10",    # mov r10, [r8]
    ]


def test_core1_to_core0_encodes_sse2_f64_store_byte_and_add_sub_imm():
    span = {"file": "f64.core", "line": 1, "col": 1}
    core1 = {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": span,
        "tags": ["@no_alloc"],
        "instructions": [
            {"node": "MovToXmm", "layer": "core1", "xmm": 0, "src": "rbx", "span": span, "tags": ["@no_alloc"]},
            {"node": "MovToXmm", "layer": "core1", "xmm": 1, "src": "r8", "span": span, "tags": ["@no_alloc"]},
            {"node": "F64BinOp", "layer": "core1", "op": "+", "span": span, "tags": ["@no_alloc"]},
            {"node": "F64BinOp", "layer": "core1", "op": "-", "span": span, "tags": ["@no_alloc"]},
            {"node": "F64BinOp", "layer": "core1", "op": "*", "span": span, "tags": ["@no_alloc"]},
            {"node": "F64BinOp", "layer": "core1", "op": "/", "span": span, "tags": ["@no_alloc"]},
            {"node": "F64Cmp", "layer": "core1", "span": span, "tags": ["@no_alloc"]},
            {"node": "MovFromXmm", "layer": "core1", "dst": "rbx", "span": span, "tags": ["@no_alloc"]},
            {"node": "StoreByte", "layer": "core1", "addr": "rcx", "src": "rdx", "span": span, "tags": ["@no_alloc"]},
            {"node": "AddImm", "layer": "core1", "dst": "r8", "imm": 32, "span": span, "tags": ["@no_alloc"]},
            {"node": "SubImm", "layer": "core1", "dst": "r10", "imm": 4, "span": span, "tags": ["@no_alloc"]},
        ],
    }
    out = lower(core1)
    validate_ir(out, "core0")
    hexes = [inst["bytes"] for inst in out["instructions"]]
    assert hexes == [
        "66480f6ec3",  # movq xmm0, rbx
        "66490f6ec8",  # movq xmm1, r8
        "f20f58c1",    # addsd xmm0, xmm1
        "f20f5cc1",    # subsd xmm0, xmm1
        "f20f59c1",    # mulsd xmm0, xmm1
        "f20f5ec1",    # divsd xmm0, xmm1
        "660f2ec1",    # ucomisd xmm0, xmm1
        "66480f7ec3",  # movq rbx, xmm0
        "8811",        # mov byte [rcx], dl
        "4983c020",    # add r8, 32
        "4983ea04",    # sub r10, 4
    ]


def test_x86_64_encoder_range_and_operand_guards():
    import pytest

    from strata.backend import x86_64

    with pytest.raises(ValueError):
        x86_64.encode_mov_imm("badreg", 1)
    with pytest.raises(ValueError):
        x86_64.encode_mov_imm("rax", 1 << 70)
    with pytest.raises(ValueError):
        x86_64.encode_add_imm8("rax", 200)
    with pytest.raises(ValueError):
        x86_64.encode_sub_imm8("rax", -200)
    with pytest.raises(ValueError):
        x86_64.encode_shl_imm("rax", 64)
    with pytest.raises(ValueError):
        x86_64.encode_jcc_rel32("jbad", 0)
    with pytest.raises(ValueError):
        x86_64.encode_jmp_rel32(1 << 40)
    with pytest.raises(ValueError):
        x86_64.encode_call_rel32(-(1 << 40))
    with pytest.raises(ValueError):
        x86_64.encode_f64_binop("%")
    with pytest.raises(ValueError):
        x86_64.encode_avx2_cmp_ymm("!=")
    # Special ModRM cases for [rsp]/[r12] (SIB) and [rbp]/[r13] (disp8=0)
    assert x86_64.encode_load_mem64("rax", "rsp").hex() == "488b0424"
    assert x86_64.encode_load_mem64("rax", "rbp").hex() == "488b4500"
    assert x86_64.format_lea_rip_mnemonic("rsi", -10) == "lea rsi, [rip - 10]"
