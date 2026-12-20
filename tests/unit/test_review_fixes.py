"""Regression tests for v0.7 review fixes:
1. Windows GetCommandLineA parser: 4096 B buffer bounds + CommandLineToArgvW backslash/quote rules
2. Optimizer Rule 3c scratch-register (r8/r9) aliasing guard
3. Option<T> vs Result<T, E> mismatch rejection on '?' operator
4. table.count() signed 64-bit constant range check
"""

from __future__ import annotations

import struct
import pytest

from strata.ir.span import TypeCheckError
from strata.frontend.parser import parse as parse_source
from strata.passes.core4_to_core3 import lower as lower_core4_to_core3
from strata.passes.core3_to_core2 import lower as lower_core3_to_core2
from strata.passes.core2_to_core1 import lower as lower_core2_to_core1
from strata.passes.optimizer import optimize_core1


# ---------------------------------------------------------------------------
# 1. Core 1 simulator for Windows GetCommandLineA argv parser
# ---------------------------------------------------------------------------


def _extract_wargv_stub() -> list[dict]:
    src = "print(os.argc())\nexit(0)\n"
    c4 = parse_source(src, filename="wargv_sim.core")
    c3 = lower_core4_to_core3(c4, target="windows-x86_64")
    c2 = lower_core3_to_core2(c3)
    c1 = lower_core2_to_core1(c2, target="windows-x86_64")
    insns = c1["instructions"]
    start = next(
        i for i, ins in enumerate(insns)
        if ins.get("node") == "CallIndirectSym" and ins.get("symbol") == ".iat.GetCommandLineA"
    )
    end = next(
        i for i in range(start, len(insns))
        if insns[i].get("node") == "Label" and insns[i].get("name") == ".L_wargv_done"
    )
    # Include the two instructions storing rcx into .global.__argc after .L_wargv_done
    return insns[start + 1 : end + 3]


def _sim_wargv(cmdline: str) -> tuple[list[str], int]:
    """Execute the emitted Core 1 GetCommandLineA parser in a guarded memory space."""
    stub = _extract_wargv_stub()
    # Skip stack restore (MovReg rsp, rbp; PopReg rbp) right after CallIndirectSym
    idx0 = 0
    while idx0 < len(stub) and stub[idx0]["node"] in ("MovReg", "PopReg") and stub[idx0].get("dst") == "rsp" or (
        idx0 < len(stub) and stub[idx0]["node"] == "PopReg"
    ):
        idx0 += 1
    stub = stub[idx0:]

    # Memory layout with 64-byte guard canaries around every region
    # [0x1000..] cmdline bytes (NUL-terminated)
    # [0x10000 - 64 .. 0x10000] guard 0xCC
    # [0x10000 .. 0x11000] .global.__win_argv_buf (4096 B)
    # [0x11000 .. 0x11040] guard 0xDD
    # [0x20000 - 64 .. 0x20000] guard 0xCC
    # [0x20000 .. 0x20200] .global.__win_argv_ptrs (64 * 8 = 512 B)
    # [0x20200 .. 0x20240] guard 0xDD
    # [0x30000 .. 0x30008] .global.__argc
    # [0x30010 .. 0x30018] .global.__argv
    mem = bytearray(0x31000)
    cmd_addr = 0x1000
    cmd_bytes = cmdline.encode("latin-1") + b"\x00"
    assert cmd_addr + len(cmd_bytes) < 0xFF00
    mem[cmd_addr : cmd_addr + len(cmd_bytes)] = cmd_bytes

    buf_addr = 0x10000
    ptrs_addr = 0x20000
    argc_addr = 0x30000
    argv_addr = 0x30010

    # Fill guard canaries
    mem[buf_addr - 64 : buf_addr] = b"\xCC" * 64
    mem[buf_addr + 4096 : buf_addr + 4096 + 64] = b"\xDD" * 64
    mem[ptrs_addr - 64 : ptrs_addr] = b"\xCC" * 64
    mem[ptrs_addr + 512 : ptrs_addr + 512 + 64] = b"\xDD" * 64

    syms = {
        ".global.__win_argv_buf": buf_addr,
        ".global.__win_argv_ptrs": ptrs_addr,
        ".global.__argc": argc_addr,
        ".global.__argv": argv_addr,
    }
    labels = {
        ins["name"]: i for i, ins in enumerate(stub) if ins.get("node") == "Label"
    }

    MASK64 = (1 << 64) - 1

    def _s64(v: int) -> int:
        v &= MASK64
        return v - (1 << 64) if v >= (1 << 63) else v

    regs: dict[str, int] = {
        r: 0 for r in ("rax", "rbx", "rcx", "rdx", "rsi", "rdi", "rbp", "rsp", "r8", "r9", "r10", "r11")
    }
    regs["rax"] = cmd_addr
    flags = {"eq": False, "lt_s": False, "lt_u": False}

    pc = 0
    steps = 0
    max_steps = 500_000
    while pc < len(stub):
        steps += 1
        assert steps < max_steps, "Infinite loop in GetCommandLineA parser"
        ins = stub[pc]
        nd = ins["node"]
        if nd == "Label":
            pc += 1
        elif nd == "MovReg":
            regs[ins["dst"]] = regs[ins["src"]] & MASK64
            pc += 1
        elif nd == "MovImm":
            regs[ins["dst"]] = ins["value"] & MASK64
            pc += 1
        elif nd == "MovSym":
            regs[ins["dst"]] = syms[ins["symbol"]] & MASK64
            pc += 1
        elif nd == "AddImm":
            regs[ins["dst"]] = (regs[ins["dst"]] + ins["imm"]) & MASK64
            pc += 1
        elif nd == "SubImm":
            regs[ins["dst"]] = (regs[ins["dst"]] - ins["imm"]) & MASK64
            pc += 1
        elif nd == "AddReg":
            regs[ins["dst"]] = (regs[ins["dst"]] + regs[ins["src"]]) & MASK64
            pc += 1
        elif nd == "ShlImm":
            regs[ins["dst"]] = (regs[ins["dst"]] << ins["imm"]) & MASK64
            pc += 1
        elif nd == "XorReg":
            regs[ins["dst"]] = (regs[ins["dst"]] ^ regs[ins["src"]]) & MASK64
            pc += 1
        elif nd == "LoadMemByte":
            addr = regs[ins["addr"]]
            regs[ins["dst"]] = mem[addr]
            pc += 1
        elif nd == "StoreByte":
            addr = regs[ins["addr"]]
            mem[addr] = regs[ins["src"]] & 0xFF
            pc += 1
        elif nd == "StoreMem64":
            addr = regs[ins["addr"]]
            mem[addr : addr + 8] = struct.pack("<Q", regs[ins["src"]] & MASK64)
            pc += 1
        elif nd == "CmpReg":
            lu = regs[ins["left"]] & MASK64
            ru = regs[ins["right"]] & MASK64
            ls = _s64(lu)
            rs = _s64(ru)
            flags["eq"] = lu == ru
            flags["lt_s"] = ls < rs
            flags["lt_u"] = lu < ru
            pc += 1
        elif nd == "Jmp":
            pc = labels[ins["target"]]
        elif nd == "Jcc":
            c = ins["cond"]
            take = (
                (c == "je" and flags["eq"])
                or (c == "jne" and not flags["eq"])
                or (c == "jl" and flags["lt_s"])
                or (c == "jge" and not flags["lt_s"])
                or (c == "jb" and flags["lt_u"])
                or (c == "jae" and not flags["lt_u"])
            )
            pc = labels[ins["target"]] if take else pc + 1
        else:
            raise AssertionError(f"Unsupported instruction in simulator: {ins}")

    # Verify all guard canaries untouched!
    assert mem[buf_addr - 64 : buf_addr] == b"\xCC" * 64, "Buffer underflow in __win_argv_buf!"
    assert mem[buf_addr + 4096 : buf_addr + 4096 + 64] == b"\xDD" * 64, "Buffer overflow in __win_argv_buf!"
    assert mem[ptrs_addr - 64 : ptrs_addr] == b"\xCC" * 64, "Pointer table underflow!"
    assert mem[ptrs_addr + 512 : ptrs_addr + 512 + 64] == b"\xDD" * 64, "Pointer table overflow!"

    argc = struct.unpack("<Q", mem[argc_addr : argc_addr + 8])[0]
    args: list[str] = []
    for i in range(argc):
        ptr = struct.unpack("<Q", mem[ptrs_addr + i * 8 : ptrs_addr + (i + 1) * 8])[0]
        assert buf_addr <= ptr < buf_addr + 4096, f"argv[{i}] pointer out of bounds: {hex(ptr)}"
        end = mem.index(0, ptr, buf_addr + 4096)
        args.append(mem[ptr:end].decode("latin-1"))
    return args, argc


@pytest.mark.parametrize(
    "cmdline,expected",
    [
        ("", []),
        ("   \t  ", []),
        ("prog.exe", ["prog.exe"]),
        ("prog.exe foo\tbar  baz", ["prog.exe", "foo", "bar", "baz"]),
        ('prog.exe "hello world" "tab\there"', ["prog.exe", "hello world", "tab\there"]),
        ('prog.exe "" a', ["prog.exe", "", "a"]),
        (r'prog.exe a\b a\\b a\\\b', ["prog.exe", r"a\b", r"a\\b", r"a\\\b"]),
        (r'prog.exe "hello \"world\""', ["prog.exe", 'hello "world"']),
        (r'prog.exe "C:\Program Files\\"', ["prog.exe", "C:\\Program Files\\"]),
        (r'prog.exe \" "\\" \\\" "\\\\"', ["prog.exe", '"', "\\", '\\"', "\\\\"]),
        (r'prog.exe \" \\" \\\" \\\\"', ["prog.exe", '"', '\\ \\" \\\\']),
        (r'prog.exe "a\\b" c\"d', ["prog.exe", r"a\\b", 'c"d']),
    ],
)
def test_wargv_parsing_and_escaping(cmdline: str, expected: list[str]) -> None:
    args, argc = _sim_wargv(cmdline)
    assert argc == len(expected)
    assert args == expected


def test_wargv_overflow_single_long_token() -> None:
    args, argc = _sim_wargv("A" * 5000)
    assert argc == 1
    assert len(args[0]) == 4095
    assert args[0] == "A" * 4095


def test_wargv_overflow_many_tokens() -> None:
    # 50 tokens of 100 chars each = 5050 bytes > 4096
    cmdline = " ".join(["x" * 100] * 50)
    args, argc = _sim_wargv(cmdline)
    assert 1 <= argc <= 41
    assert sum(len(a) + 1 for a in args) <= 4096


def test_wargv_overflow_backslash_literal_run() -> None:
    args, argc = _sim_wargv("\\" * 5000 + "z")
    assert argc == 1
    assert len(args[0]) == 4095
    assert args[0] == "\\" * 4095


def test_wargv_overflow_backslash_quote_run() -> None:
    # 10000 backslashes followed by '"' -> wants 5000 backslashes, must truncate safely at 4095
    args, argc = _sim_wargv("\\" * 10000 + '"')
    assert argc == 1
    assert len(args[0]) == 4095
    assert args[0] == "\\" * 4095


def test_wargv_exact_boundary_and_64_arg_cap() -> None:
    # Exact 4095-byte token fills [0..4094] + NUL at [4095]; second token must be skipped cleanly
    args, argc = _sim_wargv("B" * 4095 + " second")
    assert argc == 1
    assert args == ["B" * 4095]

    # 70 short tokens must cap at 64 without corrupting ptr table canaries
    args2, argc2 = _sim_wargv(" ".join(f"a{i}" for i in range(70)))
    assert argc2 == 64
    assert args2[0] == "a0"
    assert args2[-1] == "a63"


# ---------------------------------------------------------------------------
# 2. Optimizer Rule 3c scratch-register aliasing
# ---------------------------------------------------------------------------


def _mk_c1(insns: list[dict]) -> dict:
    sp = {"file": "t.core", "line": 1, "col": 1}
    return {
        "node": "Module",
        "layer": "core1",
        "arch": "x86_64",
        "span": sp,
        "tags": [],
        "instructions": [{**ins, "layer": "core1", "span": sp, "tags": []} for ins in insns],
    }


def _eval_reg_seq(insns: list[dict], init: dict[str, int]) -> dict[str, int]:
    regs = dict(init)
    for ins in insns:
        if ins["node"] == "MovReg":
            regs[ins["dst"]] = regs[ins["src"]]
        elif ins["node"] == "AddReg":
            regs[ins["dst"]] = regs[ins["dst"]] + regs[ins["src"]]
        else:
            raise AssertionError(f"Unexpected instruction: {ins}")
    return regs


def test_rule_3c_rejects_r8_r9_aliasing() -> None:
    # mov r8, rax; mov r9, r8; add r8, r9; mov rax, r8 -> computes rax = rax + rax (must NOT fold to add rax, r8!)
    c1 = _mk_c1(
        [
            {"node": "MovReg", "dst": "r8", "src": "rax"},
            {"node": "MovReg", "dst": "r9", "src": "r8"},
            {"node": "AddReg", "dst": "r8", "src": "r9"},
            {"node": "MovReg", "dst": "rax", "src": "r8"},
        ]
    )
    opt = optimize_core1(c1)
    assert opt["instructions"] != [
        {**opt["instructions"][0], "node": "AddReg", "dst": "rax", "src": "r8"}
    ]
    res = _eval_reg_seq(opt["instructions"], {"rax": 21, "r8": 999, "r9": 888})
    assert res["rax"] == 42

    # mov r8, r9; mov r9, rax; add r8, r9; mov rax, r8 -> computes rax = old_r9 + rax (must NOT fold to add rax, r9!)
    c1_b = _mk_c1(
        [
            {"node": "MovReg", "dst": "r8", "src": "r9"},
            {"node": "MovReg", "dst": "r9", "src": "rax"},
            {"node": "AddReg", "dst": "r8", "src": "r9"},
            {"node": "MovReg", "dst": "rax", "src": "r8"},
        ]
    )
    opt_b = optimize_core1(c1_b)
    res_b = _eval_reg_seq(opt_b["instructions"], {"rax": 10, "r8": 999, "r9": 5})
    assert res_b["rax"] == 15

    # Non-aliasing registers STILL fold cleanly: mov r8, rbx; mov r9, rcx; add r8, r9; mov rbx, r8 -> add rbx, rcx
    c1_ok = _mk_c1(
        [
            {"node": "MovReg", "dst": "r8", "src": "rbx"},
            {"node": "MovReg", "dst": "r9", "src": "rcx"},
            {"node": "AddReg", "dst": "r8", "src": "r9"},
            {"node": "MovReg", "dst": "rbx", "src": "r8"},
        ]
    )
    opt_ok = optimize_core1(c1_ok)
    assert len(opt_ok["instructions"]) == 1
    assert opt_ok["instructions"][0]["node"] == "AddReg"
    assert opt_ok["instructions"][0]["dst"] == "rbx"
    assert opt_ok["instructions"][0]["src"] == "rcx"


# ---------------------------------------------------------------------------
# 3. Option<T> vs Result<T, E> mismatch on '?' operator
# ---------------------------------------------------------------------------


def test_try_operator_rejects_option_in_result_and_vice_versa() -> None:
    src_opt_in_res = """
fn find_val(x: i64) -> Option<i64> {
    if x > 0 { return Some(x) }
    return None
}
fn caller(x: i64) -> Result<i64, i64> {
    v = find_val(x)?
    return Ok(v)
}
print(0)
exit(0)
"""
    with pytest.raises(TypeCheckError, match=r"Cannot use '\?' on Option<T> inside a function returning Result<T, E>"):
        lower_core4_to_core3(parse_source(src_opt_in_res, filename="t1.core"))

    src_res_in_opt = """
fn parse_val(x: i64) -> Result<i64, i64> {
    if x > 0 { return Ok(x) }
    return Err(42)
}
fn caller(x: i64) -> Option<i64> {
    if x > 0 {
        v = parse_val(x)?
        return Some(v)
    }
    return None
}
print(0)
exit(0)
"""
    with pytest.raises(TypeCheckError, match=r"Cannot use '\?' on Result<T, E> inside a function returning Option<T>"):
        lower_core4_to_core3(parse_source(src_res_in_opt, filename="t2.core"))

    # Matching kinds still compile cleanly
    src_matching = """
fn find_val(x: i64) -> Option<i64> {
    if x > 0 { return Some(x) }
    return None
}
fn opt_caller(x: i64) -> Option<i64> {
    if x > 0 {
        v = find_val(x)?
        return Some(v + 1)
    }
    return None
}
fn parse_val(x: i64) -> Result<i64, i64> {
    if x > 0 { return Ok(x) }
    return Err(7)
}
fn res_caller(x: i64) -> Result<i64, i64> {
    parse_val(x)?
    return Ok(1)
}
match opt_caller(5) {
    Some(v) { print(v) }
    None { print(0) }
}
match res_caller(5) {
    Ok(v) { print(v) }
    Err(e) { print(e) }
}
exit(0)
"""
    c3 = lower_core4_to_core3(parse_source(src_matching, filename="t3.core"))
    assert c3["layer"] == "core3"


# ---------------------------------------------------------------------------
# 4. table.count() signed 64-bit constant overflow check
# ---------------------------------------------------------------------------


def test_table_count_const_overflow_raises_type_error() -> None:
    src_hi = """
table t[4] { x: i64 }
c = t.count(x < 9223372036854775808)
print(c)
exit(0)
"""
    with pytest.raises(TypeCheckError, match="out of signed 64-bit integer range"):
        lower_core4_to_core3(parse_source(src_hi, filename="ovf_hi.core"))

    src_lo = """
table t[4] { x: i64 }
c = t.count(x > -9223372036854775809)
print(c)
exit(0)
"""
    with pytest.raises(TypeCheckError, match="out of signed 64-bit integer range"):
        lower_core4_to_core3(parse_source(src_lo, filename="ovf_lo.core"))

    # Min/Max i64 boundaries are accepted
    src_ok = """
table t[4] { x: i64 }
c1 = t.count(x < 9223372036854775807)
c2 = t.count(x > -9223372036854775808)
print(c1 + c2)
exit(0)
"""
    c3 = lower_core4_to_core3(parse_source(src_ok, filename="ovf_ok.core"))
    assert c3["layer"] == "core3"
