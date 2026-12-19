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


def emit_elf64(
    code: bytes,
    *,
    writable: bool = False,
    symbols: list[tuple[str, int]] | None = None,
) -> bytes:
    """Package raw x86-64 machine code into a standalone Linux ELF64 executable."""
    if not code:
        raise ValueError("Cannot emit ELF64 executable with empty machine code")

    total_size = ELF_ENTRY_OFFSET + len(code)
    entry_addr = ELF_BASE_ADDR + ELF_ENTRY_OFFSET

    # Optional ELF64 symbol table sections (.symtab, .strtab, .shstrtab) for gdb/nm/readelf
    trailing = b""
    shoff = 0
    shnum = 0
    shstrndx = 0
    if symbols is not None:
        shstrtab = bytearray(b"\x00")
        sh_names: dict[str, int] = {}
        for sname in (".text", ".symtab", ".strtab", ".shstrtab"):
            sh_names[sname] = len(shstrtab)
            shstrtab.extend(sname.encode("utf-8") + b"\x00")

        strtab = bytearray(b"\x00")
        sym_entries = bytearray(24)  # STN_UNDEF (index 0)
        for sym_name, sym_off in symbols:
            name_off = len(strtab)
            strtab.extend(sym_name.encode("utf-8") + b"\x00")
            # Elf64_Sym: st_name(I), st_info(B), st_other(B), st_shndx(H), st_value(Q), st_size(Q)
            sym_entries.extend(
                struct.pack(
                    "<IBBHQQ",
                    name_off,
                    0x12,  # STB_GLOBAL (1) << 4 | STT_FUNC (2)
                    0,
                    1,  # section index 1 (.text)
                    entry_addr + sym_off,
                    0,
                )
            )

        # Align trailing section data to 8 bytes
        pad_len = (-total_size) & 7
        cur = total_size + pad_len
        symtab_off = cur
        cur += len(sym_entries)
        strtab_off = cur
        cur += len(strtab)
        shstrtab_off = cur
        cur += len(shstrtab)
        sh_pad = (-cur) & 7
        shoff = cur + sh_pad
        shnum = 5
        shstrndx = 4

        # Section headers (5 * 64 bytes): NULL, .text, .symtab, .strtab, .shstrtab
        shdrs = bytearray(64)  # index 0: SHT_NULL
        # 1: .text (SHT_PROGBITS=1, SHF_ALLOC|SHF_EXECINSTR=6)
        shdrs.extend(
            struct.pack(
                "<IIQQQQIIQQ",
                sh_names[".text"], 1, 6, entry_addr, ELF_ENTRY_OFFSET, len(code), 0, 0, 16, 0
            )
        )
        # 2: .symtab (SHT_SYMTAB=2, sh_link=3 (.strtab), sh_info=1 (first global), sh_entsize=24)
        shdrs.extend(
            struct.pack(
                "<IIQQQQIIQQ",
                sh_names[".symtab"], 2, 0, 0, symtab_off, len(sym_entries), 3, 1, 8, 24
            )
        )
        # 3: .strtab (SHT_STRTAB=3)
        shdrs.extend(
            struct.pack(
                "<IIQQQQIIQQ",
                sh_names[".strtab"], 3, 0, 0, strtab_off, len(strtab), 0, 0, 1, 0
            )
        )
        # 4: .shstrtab (SHT_STRTAB=3)
        shdrs.extend(
            struct.pack(
                "<IIQQQQIIQQ",
                sh_names[".shstrtab"], 3, 0, 0, shstrtab_off, len(shstrtab), 0, 0, 1, 0
            )
        )
        trailing = (
            (b"\x00" * pad_len)
            + bytes(sym_entries)
            + bytes(strtab)
            + bytes(shstrtab)
            + (b"\x00" * sh_pad)
            + bytes(shdrs)
        )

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
        shoff,  # e_shoff
        0,  # e_flags
        ELF_EHDR_SIZE,  # e_ehsize
        ELF_PHDR_SIZE,  # e_phentsize
        1,  # e_phnum
        64 if shnum else 0,  # e_shentsize
        shnum,  # e_shnum
        shstrndx,  # e_shstrndx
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

    return ehdr + phdr + code + trailing


def emit_from_core0(core0_ir: dict[str, Any], *, debug: bool = False) -> bytes:
    """Emit a standalone Linux ELF64 executable from validated Core 0 MachineCode IR."""
    validate_ir(core0_ir, "core0")
    text_bytes = b"".join(bytes.fromhex(inst["bytes"]) for inst in core0_ir["instructions"])
    rodata_entries = core0_ir.get("rodata", [])
    rodata_bytes = b"".join(bytes.fromhex(entry["bytes"]) for entry in rodata_entries)
    needs_write = any(entry["label"].startswith(".global.") for entry in rodata_entries)
    syms: list[tuple[str, int]] | None = None
    if debug:
        syms = [("_start", 0)]
        for s in core0_ir.get("symbols", []):
            syms.append((s["name"], int(s["offset"])))
    return emit_elf64(text_bytes + rodata_bytes, writable=needs_write, symbols=syms)
