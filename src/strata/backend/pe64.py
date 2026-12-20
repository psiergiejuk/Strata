from __future__ import annotations

import struct
from typing import Any

from strata.ir.validator import validate_ir

PE_IMAGE_BASE = 0x0000000140000000
PE_FILE_ALIGN = 0x200
PE_SECT_ALIGN = 0x1000

KERNEL32_IMPORTS = ("ExitProcess", "GetStdHandle", "WriteFile", "VirtualAlloc")


def _align(val: int, align: int) -> int:
    return (val + align - 1) & ~(align - 1)


def _build_rdata_section(
    rdata_rva: int,
    ro_entries: list[tuple[str, bytes]],
) -> tuple[bytes, dict[str, int], int, int, int, int]:
    """Build .rdata containing IAT, Import Directory for KERNEL32.dll, Hint/Names, and program .rodata."""
    n_imp = len(KERNEL32_IMPORTS)
    iat_off = 0
    iat_size = (n_imp + 1) * 8
    idt_off = iat_off + iat_size
    idt_size = 40  # 1 IMAGE_IMPORT_DESCRIPTOR (20 B) + 20 B null terminator
    ilt_off = idt_off + idt_size
    ilt_size = (n_imp + 1) * 8
    names_off = ilt_off + ilt_size

    buf = bytearray(names_off)
    hint_rvas: list[int] = []
    for name in KERNEL32_IMPORTS:
        if len(buf) & 1:
            buf.append(0)
        hint_rvas.append(rdata_rva + len(buf))
        buf.extend(struct.pack("<H", 0))  # Hint = 0
        buf.extend(name.encode("ascii") + b"\x00")

    dll_name_rva = rdata_rva + len(buf)
    buf.extend(b"KERNEL32.dll\x00")

    # Fill IAT and ILT with RVAs to Hint/Name entries
    sym_rvas: dict[str, int] = {}
    for idx, (name, hrva) in enumerate(zip(KERNEL32_IMPORTS, hint_rvas)):
        struct.pack_into("<Q", buf, iat_off + idx * 8, hrva)
        struct.pack_into("<Q", buf, ilt_off + idx * 8, hrva)
        sym_rvas[f".iat.{name}"] = rdata_rva + iat_off + idx * 8

    # Fill Import Directory Table entry for KERNEL32.dll
    struct.pack_into(
        "<IIIII",
        buf,
        idt_off,
        rdata_rva + ilt_off,  # OriginalFirstThunk (ILT)
        0,  # TimeDateStamp
        0,  # ForwarderChain
        dll_name_rva,  # Name
        rdata_rva + iat_off,  # FirstThunk (IAT)
    )

    # Align and append program .rodata entries
    pad = (-len(buf)) & 15
    buf.extend(b"\x00" * pad)
    for label, raw in ro_entries:
        sym_rvas[label] = rdata_rva + len(buf)
        buf.extend(raw)

    return bytes(buf), sym_rvas, rdata_rva + idt_off, idt_size, rdata_rva + iat_off, iat_size


def emit_pe64(
    text_bytes: bytes,
    ro_entries: list[tuple[str, bytes]],
    rw_entries: list[tuple[str, bytes]],
    relocs: list[tuple[int, str]],
) -> bytes:
    """Emit a standalone Windows x64 PE32+ executable (.exe) importing only KERNEL32.dll (W^X)."""
    if not text_bytes:
        raise ValueError("Cannot emit PE32+ executable with empty machine code")

    text_rva = PE_SECT_ALIGN  # 0x1000
    text_vsize = len(text_bytes)
    text_raw_size = _align(text_vsize, PE_FILE_ALIGN)
    text_file_off = PE_FILE_ALIGN  # 0x200

    rdata_rva = text_rva + _align(text_vsize, PE_SECT_ALIGN)
    rdata_bytes, sym_rvas, idt_rva, idt_size, iat_rva, iat_size = _build_rdata_section(rdata_rva, ro_entries)
    rdata_vsize = len(rdata_bytes)
    rdata_raw_size = _align(rdata_vsize, PE_FILE_ALIGN)
    rdata_file_off = text_file_off + text_raw_size

    has_data = bool(rw_entries)
    data_rva = rdata_rva + _align(rdata_vsize, PE_SECT_ALIGN)
    data_buf = bytearray()
    if has_data:
        for label, raw in rw_entries:
            sym_rvas[label] = data_rva + len(data_buf)
            data_buf.extend(raw)
    data_bytes = bytes(data_buf)
    data_vsize = len(data_bytes)
    data_raw_size = _align(data_vsize, PE_FILE_ALIGN) if has_data else 0
    data_file_off = rdata_file_off + rdata_raw_size

    # Patch all RIP-relative relocations in .text
    patched_text = bytearray(text_bytes)
    for patch_off, sym_name in relocs:
        if sym_name not in sym_rvas:
            raise ValueError(f"Unresolved PE64 symbol: '{sym_name}'")
        target_rva = sym_rvas[sym_name]
        rip_rva = text_rva + patch_off + 4
        disp = target_rva - rip_rva
        struct.pack_into("<i", patched_text, patch_off, disp)

    num_sections = 3 if has_data else 2
    size_of_image = (data_rva + _align(data_vsize, PE_SECT_ALIGN)) if has_data else (rdata_rva + _align(rdata_vsize, PE_SECT_ALIGN))

    # 1) DOS Header (64 bytes, e_lfanew = 0x40)
    dos_hdr = bytearray(64)
    dos_hdr[0:2] = b"MZ"
    struct.pack_into("<I", dos_hdr, 0x3C, 0x40)

    # 2) PE Signature + COFF File Header (4 + 20 = 24 bytes)
    pe_sig = b"PE\x00\x00"
    coff_hdr = struct.pack(
        "<HHIIIHH",
        0x8664,  # Machine: AMD64
        num_sections,
        0,  # TimeDateStamp (deterministic)
        0,  # PointerToSymbolTable
        0,  # NumberOfSymbols
        240,  # SizeOfOptionalHeader (PE32+)
        0x0022,  # Characteristics: EXECUTABLE_IMAGE | LARGE_ADDRESS_AWARE
    )

    # 3) PE32+ Optional Header (240 bytes)
    opt_hdr = bytearray(240)
    struct.pack_into(
        "<HBBIIIIIQIIHHHHHHIIIIHHQQQQII",
        opt_hdr,
        0,
        0x020B,  # Magic: PE32+
        1,  # MajorLinkerVersion
        0,  # MinorLinkerVersion
        text_raw_size,  # SizeOfCode
        rdata_raw_size + data_raw_size,  # SizeOfInitializedData
        0,  # SizeOfUninitializedData
        text_rva,  # AddressOfEntryPoint
        text_rva,  # BaseOfCode
        PE_IMAGE_BASE,
        PE_SECT_ALIGN,
        PE_FILE_ALIGN,
        6,  # MajorOperatingSystemVersion
        0,  # MinorOperatingSystemVersion
        0,  # MajorImageVersion
        0,  # MinorImageVersion
        6,  # MajorSubsystemVersion
        0,  # MinorSubsystemVersion
        0,  # Win32VersionValue
        size_of_image,
        PE_FILE_ALIGN,  # SizeOfHeaders (0x200)
        0,  # CheckSum
        3,  # Subsystem: IMAGE_SUBSYSTEM_WINDOWS_CUI (console)
        0x0100,  # DllCharacteristics: NX_COMPAT (DEP/W^X)
        0x100000,  # SizeOfStackReserve (1 MB)
        0x1000,  # SizeOfStackCommit
        0x100000,  # SizeOfHeapReserve
        0x1000,  # SizeOfHeapCommit
        0,  # LoaderFlags
        16,  # NumberOfRvaAndSizes
    )
    # DataDirectory[1] = Import Table, DataDirectory[12] = IAT (starts at opt_hdr offset 112)
    struct.pack_into("<II", opt_hdr, 112 + 1 * 8, idt_rva, idt_size)
    struct.pack_into("<II", opt_hdr, 112 + 12 * 8, iat_rva, iat_size)

    # 4) Section Headers (40 bytes each; strictly W^X!)
    def _sect_hdr(name: bytes, vsize: int, rva: int, raw_size: int, file_off: int, chars: int) -> bytes:
        return struct.pack("<8sIIIIIIHHI", name.ljust(8, b"\x00"), vsize, rva, raw_size, file_off, 0, 0, 0, 0, chars)

    sec_hdrs = bytearray()
    sec_hdrs.extend(_sect_hdr(b".text", text_vsize, text_rva, text_raw_size, text_file_off, 0x60000020))  # R+X
    sec_hdrs.extend(_sect_hdr(b".rdata", rdata_vsize, rdata_rva, rdata_raw_size, rdata_file_off, 0x40000040))  # R
    if has_data:
        sec_hdrs.extend(_sect_hdr(b".data", data_vsize, data_rva, data_raw_size, data_file_off, 0xC0000040))  # R+W

    headers = bytes(dos_hdr) + pe_sig + coff_hdr + bytes(opt_hdr) + bytes(sec_hdrs)
    assert len(headers) <= PE_FILE_ALIGN
    out = bytearray(headers.ljust(PE_FILE_ALIGN, b"\x00"))
    out.extend(bytes(patched_text).ljust(text_raw_size, b"\x00"))
    out.extend(rdata_bytes.ljust(rdata_raw_size, b"\x00"))
    if has_data:
        out.extend(data_bytes.ljust(data_raw_size, b"\x00"))
    return bytes(out)


def emit_pe64_from_core0(core0_ir: dict[str, Any]) -> bytes:
    """Emit a standalone Windows x64 PE32+ executable from validated Core 0 MachineCode IR."""
    validate_ir(core0_ir, "core0")
    text_bytes = b"".join(bytes.fromhex(inst["bytes"]) for inst in core0_ir["instructions"])
    ro_entries: list[tuple[str, bytes]] = []
    rw_entries: list[tuple[str, bytes]] = []
    for entry in core0_ir.get("rodata", []):
        raw = bytes.fromhex(entry["bytes"])
        if entry["label"].startswith(".global."):
            rw_entries.append((entry["label"], raw))
        else:
            ro_entries.append((entry["label"], raw))
    relocs = [(int(r["offset"]), str(r["symbol"])) for r in core0_ir.get("pe_relocs", [])]
    return emit_pe64(text_bytes, ro_entries, rw_entries, relocs)
