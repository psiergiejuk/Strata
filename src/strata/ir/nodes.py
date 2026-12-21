from __future__ import annotations

from typing import Any

VALID_LAYERS: tuple[str, ...] = ("core4", "core3", "core2", "core1", "core0")

X86_64_REGISTERS: frozenset[str] = frozenset(
    {
        "rax",
        "rbx",
        "rcx",
        "rdx",
        "rsi",
        "rdi",
        "rbp",
        "rsp",
        "r8",
        "r9",
        "r10",
        "r11",
        "r12",
        "r13",
        "r14",
        "r15",
    }
)

SIMD_REGISTERS: frozenset[str] = frozenset(
    {f"xmm{i}" for i in range(16)} | {f"ymm{i}" for i in range(16)}
)

SUPPORTED_ARCHS: frozenset[str] = frozenset({"x86_64"})

INT_TYPES: frozenset[str] = frozenset({"i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64"})
FLOAT_TYPES: frozenset[str] = frozenset({"f64"})
SLICE_TYPES: frozenset[str] = frozenset({"[]u8"})
SCALAR_TYPES: frozenset[str] = INT_TYPES | FLOAT_TYPES | frozenset({"bool"})
VALUE_TYPES: frozenset[str] = SCALAR_TYPES | SLICE_TYPES


def copy_span(span: dict[str, Any]) -> dict[str, Any]:
    return {"file": span["file"], "line": span["line"], "col": span["col"]}


def copy_tags(tags: list[str]) -> list[str]:
    return list(tags)
