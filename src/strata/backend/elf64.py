from __future__ import annotations

import struct
from typing import Any

from strata.ir.validator import validate_ir

ELF_BASE_ADDR = 0x400000
ELF_EHDR_SIZE = 64
ELF_PHDR_SIZE = 56
ELF_ENTRY_OFFSET = ELF_EHDR_SIZE + ELF_PHDR_SIZE  # 120 (0x78)

PT_LOAD = 1
PF_X = 1
PF_W = 2
PF_R = 4


def emit_elf64(code: bytes, *, writable: bool = False) -> bytes:
    """Package raw x86-64 machine code into a standalone Linux ELF64 executable."""
    if not code:
        raise ValueError("Cannot emit ELF64 executable with empty machine code")

    total_size = ELF_ENTRY_OFFSET + len(code)
    entry_addr = ELF_BASE_ADDR + ELF_ENTRY_OFFSET

    # ELF64 File Header (64 bytes)
    e_ident = (
        b"\x7fELF"  # EI_MAG0..3
        b"\x02"  # ELFCLASS64
        b"\x01"  # ELFDATA2LSB
        b"\x01"  # EV_CURRENT
        b"\x00"  # ELFOSABI_NONE
        + b"\x00" * 8
    )
    ehdr = e_ident + struct.pack(
        "<HHIQQQIHHHHHH",
        2,  # e_type: ET_EXEC
        62,  # e_machine: EM_X86_64
        1,  # e_version: EV_CURRENT
        entry_addr,  # e_entry
        ELF_EHDR_SIZE,  # e_phoff
        0,  # e_shoff
        0,  # e_flags
        ELF_EHDR_SIZE,  # e_ehsize
        ELF_PHDR_SIZE,  # e_phentsize
        1,  # e_phnum
        0,  # e_shentsize
        0,  # e_shnum
        0,  # e_shstrndx
    )

    # Single PT_LOAD Program Header (56 bytes) mapping the file at ELF_BASE_ADDR
    flags = (PF_R | PF_W | PF_X) if writable else (PF_R | PF_X)
    phdr = struct.pack(
        "<IIQQQQQQ",
        PT_LOAD,  # p_type
        flags,  # p_flags
        0,  # p_offset
        ELF_BASE_ADDR,  # p_vaddr
        ELF_BASE_ADDR,  # p_paddr
        total_size,  # p_filesz
        total_size,  # p_memsz
        0x1000,  # p_align
    )

    return ehdr + phdr + code


def emit_from_core0(core0_ir: dict[str, Any]) -> bytes:
    """Emit a standalone Linux ELF64 executable from validated Core 0 MachineCode IR."""
    validate_ir(core0_ir, "core0")
    text_bytes = b"".join(bytes.fromhex(inst["bytes"]) for inst in core0_ir["instructions"])
    rodata_entries = core0_ir.get("rodata", [])
    rodata_bytes = b"".join(bytes.fromhex(entry["bytes"]) for entry in rodata_entries)
    needs_write = any(entry["label"].startswith(".global.") for entry in rodata_entries)
    return emit_elf64(text_bytes + rodata_bytes, writable=needs_write)
