from __future__ import annotations

import struct

import pytest

from strata.backend.elf64 import ELF_BASE_ADDR, ELF_ENTRY_OFFSET, emit_elf64, emit_from_core0


def test_emit_elf64_header_layout():
    code = bytes.fromhex("b83c000000bf2a0000000f05")
    elf = emit_elf64(code)

    # ELF64 header (64 bytes) + 1 Program header (56 bytes) = 120 bytes (0x78)
    assert ELF_ENTRY_OFFSET == 120
    assert len(elf) == 120 + len(code)

    # ELF magic, 64-bit, little-endian, version 1
    assert elf[0:4] == b"\x7fELF"
    assert elf[4] == 2  # ELFCLASS64
    assert elf[5] == 1  # ELFDATA2LSB
    assert elf[6] == 1  # EV_CURRENT

    e_type, e_machine, e_version, e_entry, e_phoff = struct.unpack_from("<HHIQQ", elf, 16)
    assert e_type == 2  # ET_EXEC
    assert e_machine == 62  # EM_X86_64
    assert e_version == 1
    assert e_entry == ELF_BASE_ADDR + ELF_ENTRY_OFFSET
    assert e_phoff == 64

    # Machine code placed verbatim right after headers
    assert elf[120:] == code


def test_emit_elf64_rejects_empty_code():
    with pytest.raises(ValueError):
        emit_elf64(b"")


def test_emit_from_core0_concatenates_instruction_bytes():
    core0 = {
        "node": "MachineCode",
        "layer": "core0",
        "arch": "x86_64",
        "span": {"file": "main.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "instructions": [
            {
                "node": "EncodedInst",
                "layer": "core0",
                "bytes": "b83c000000",
                "mnemonic": "mov eax, 60",
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
            },
            {
                "node": "EncodedInst",
                "layer": "core0",
                "bytes": "bf2a000000",
                "mnemonic": "mov edi, 42",
                "span": {"file": "main.core", "line": 1, "col": 6},
                "tags": ["@no_alloc"],
            },
            {
                "node": "EncodedInst",
                "layer": "core0",
                "bytes": "0f05",
                "mnemonic": "syscall",
                "span": {"file": "main.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
            },
        ],
    }
    elf = emit_from_core0(core0)
    assert elf[120:] == bytes.fromhex("b83c000000bf2a0000000f05")


def test_emit_from_core0_appends_rodata_after_text():
    core0 = {
        "node": "MachineCode",
        "layer": "core0",
        "arch": "x86_64",
        "span": {"file": "hello.core", "line": 1, "col": 1},
        "tags": ["@no_alloc"],
        "rodata": [
            {
                "label": ".rodata.0",
                "bytes": b"Hi\n".hex(),
                "span": {"file": "hello.core", "line": 1, "col": 7},
            }
        ],
        "instructions": [
            {
                "node": "EncodedInst",
                "layer": "core0",
                "bytes": "0f05",
                "mnemonic": "syscall",
                "span": {"file": "hello.core", "line": 1, "col": 1},
                "tags": ["@no_alloc"],
            }
        ],
    }
    elf = emit_from_core0(core0)
    assert elf[120:] == b"\x0f\x05Hi\n"
