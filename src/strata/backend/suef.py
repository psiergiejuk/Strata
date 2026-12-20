from __future__ import annotations

import hashlib
import os
import platform
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from strata.backend.pe64 import STRATA_UNIVERSAL_MAGIC

SUEF_FOOTER_MAGIC = b"SUEF\x01\x00\x00\x00"
SUEF_VERSION = 1
SUEF_ENTRY_FMT = "<HHIQQ32s"
SUEF_ENTRY_SIZE = struct.calcsize(SUEF_ENTRY_FMT)  # 56 bytes
SUEF_FOOTER_FMT = "<8sQIIQ"
SUEF_FOOTER_SIZE = struct.calcsize(SUEF_FOOTER_FMT)  # 32 bytes

OS_IDS: dict[str, int] = {
    "linux": 1,
    "windows": 2,
    "macos": 3,
    "freebsd": 4,
}
ID_TO_OS: dict[int, str] = {v: k for k, v in OS_IDS.items()}

ARCH_IDS: dict[str, int] = {
    "x86_64": 1,
    "arm64": 2,
    "riscv64": 3,
}
ID_TO_ARCH: dict[int, str] = {v: k for k, v in ARCH_IDS.items()}

SLICE_FLAG_OUTER_PE = 1 << 0
SLICE_FLAG_WX_VERIFIED = 1 << 1


@dataclass(frozen=True)
class SuefSlice:
    os_name: str
    arch: str
    flags: int
    offset: int
    size: int
    sha256: str

    @property
    def target(self) -> str:
        return f"{self.os_name}-{self.arch}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "os": self.os_name,
            "arch": self.arch,
            "offset": self.offset,
            "size": self.size,
            "sha256": self.sha256,
            "outer_pe": bool(self.flags & SLICE_FLAG_OUTER_PE),
            "wx_verified": bool(self.flags & SLICE_FLAG_WX_VERIFIED),
        }


def _parse_target(target: str) -> tuple[str, str]:
    if "-" not in target:
        raise ValueError(f"Invalid target '{target}' (expected '<os>-<arch>')")
    os_name, arch = target.split("-", 1)
    if os_name not in OS_IDS:
        raise ValueError(f"Unsupported SUEF OS: '{os_name}'")
    if arch not in ARCH_IDS:
        raise ValueError(f"Unsupported SUEF arch: '{arch}'")
    return os_name, arch


def _verify_pe64_wx(data: bytes) -> bool:
    """Verify PE32+ headers enforce W^X (NX_COMPAT set, zero writable+executable sections)."""
    if len(data) < 0x40 or data[0:2] != b"MZ":
        return False
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off : pe_off + 4] != b"PE\x00\x00":
        return False
    num_sections = struct.unpack_from("<H", data, pe_off + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe_off + 20)[0]
    opt_off = pe_off + 24
    if opt_off + opt_size > len(data) or opt_size < 72:
        return False
    opt_magic = struct.unpack_from("<H", data, opt_off)[0]
    if opt_magic != 0x20B:  # PE32+
        return False
    dll_chars = struct.unpack_from("<H", data, opt_off + 70)[0]
    if not (dll_chars & 0x0100):  # IMAGE_DLLCHARACTERISTICS_NX_COMPAT
        return False
    sec_off = opt_off + opt_size
    if sec_off + num_sections * 40 > len(data) or num_sections == 0:
        return False
    for i in range(num_sections):
        chars = struct.unpack_from("<I", data, sec_off + i * 40 + 36)[0]
        if (chars & 0x20000000) and (chars & 0x80000000):  # MEM_EXECUTE | MEM_WRITE
            return False
    return True


def _verify_elf64_wx(data: bytes) -> bool:
    """Verify ELF64 program headers enforce W^X (zero PT_LOAD segments with PF_W | PF_X)."""
    if len(data) < 64 or data[0:4] != b"\x7fELF" or data[4] != 2:  # ELFCLASS64
        return False
    e_phoff = struct.unpack_from("<Q", data, 32)[0]
    e_phentsize = struct.unpack_from("<H", data, 54)[0]
    e_phnum = struct.unpack_from("<H", data, 56)[0]
    if e_phnum == 0 or e_phentsize < 56 or e_phoff + e_phnum * e_phentsize > len(data):
        return False
    has_load = False
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_flags = struct.unpack_from("<II", data, off)
        if p_type == 1:  # PT_LOAD
            has_load = True
            if (p_flags & 1) and (p_flags & 2):  # PF_X | PF_W
                return False
    return has_load


def pack_suef(pe64_bytes: bytes, extra_slices: dict[str, bytes]) -> bytes:
    """Pack a valid W^X Windows PE32+ executable and one or more native OS/arch slices into SUEF v1.

    The resulting file:
      - Starts with a valid W^X PE32+ executable carrying ``STRATA\\x01\\x00`` at offset 0x40
        (matched by Linux ``binfmt_misc`` without colliding with regular Windows ``.exe`` files).
      - Runs directly on Windows x86-64 with 0 ns overhead and zero installation.
      - Carries indexed, SHA-256-verified native slices (e.g. ``linux-x86_64`` ELF64) in the
        PE overlay, followed by a compact SUEF v1 Table of Contents and 32-byte EOF footer.
    """
    if len(pe64_bytes) < 0x50 or pe64_bytes[0:2] != b"MZ":
        raise ValueError("SUEF outer binary must be a valid PE32+ executable")
    if pe64_bytes[0x40:0x48] != STRATA_UNIVERSAL_MAGIC:
        raise ValueError("SUEF outer PE32+ must be emitted with universal_magic=True (STRATA\\x01\\x00 at 0x40)")

    outer_flags = SLICE_FLAG_OUTER_PE | (SLICE_FLAG_WX_VERIFIED if _verify_pe64_wx(pe64_bytes) else 0)
    out = bytearray(pe64_bytes)
    entries: list[tuple[int, int, int, int, int, bytes]] = [
        (
            OS_IDS["windows"],
            ARCH_IDS["x86_64"],
            outer_flags,
            0,
            len(pe64_bytes),
            hashlib.sha256(pe64_bytes).digest(),
        )
    ]

    for target, payload in extra_slices.items():
        os_name, arch = _parse_target(target)
        pad = (-len(out)) & 15
        if pad:
            out.extend(b"\x00" * pad)
        off = len(out)
        out.extend(payload)
        wx_flag = SLICE_FLAG_WX_VERIFIED if (os_name in ("linux", "freebsd") and _verify_elf64_wx(payload)) else 0
        entries.append(
            (
                OS_IDS[os_name],
                ARCH_IDS[arch],
                wx_flag,
                off,
                len(payload),
                hashlib.sha256(payload).digest(),
            )
        )

    pad = (-len(out)) & 15
    if pad:
        out.extend(b"\x00" * pad)
    toc_offset = len(out)
    for os_id, arch_id, flags, off, size, digest in entries:
        out.extend(struct.pack(SUEF_ENTRY_FMT, os_id, arch_id, flags, off, size, digest))

    total_size = len(out) + SUEF_FOOTER_SIZE
    out.extend(
        struct.pack(
            SUEF_FOOTER_FMT,
            SUEF_FOOTER_MAGIC,
            toc_offset,
            len(entries),
            SUEF_VERSION,
            total_size,
        )
    )
    return bytes(out)


def parse_suef(data: bytes) -> list[SuefSlice]:
    """Parse and SHA-256-verify all slices in a SUEF v1 universal executable."""
    if len(data) < SUEF_FOOTER_SIZE:
        raise ValueError("File is too small to be a SUEF universal binary")
    magic, toc_offset, slice_count, version, total_size = struct.unpack(
        SUEF_FOOTER_FMT, data[-SUEF_FOOTER_SIZE:]
    )
    if magic != SUEF_FOOTER_MAGIC:
        raise ValueError("Not a STRATA SUEF v1 universal binary (invalid footer magic)")
    if version != SUEF_VERSION:
        raise ValueError(f"Unsupported SUEF version: {version}")
    if total_size != len(data):
        raise ValueError(f"SUEF size mismatch: header expects {total_size} bytes, got {len(data)}")
    toc_end = toc_offset + slice_count * SUEF_ENTRY_SIZE
    if toc_offset > len(data) - SUEF_FOOTER_SIZE or toc_end > len(data) - SUEF_FOOTER_SIZE:
        raise ValueError("Corrupt SUEF Table of Contents bounds")

    slices: list[SuefSlice] = []
    seen_targets: set[str] = set()
    ranges: list[tuple[int, int]] = []
    for i in range(slice_count):
        pos = toc_offset + i * SUEF_ENTRY_SIZE
        os_id, arch_id, flags, off, size, digest = struct.unpack(
            SUEF_ENTRY_FMT, data[pos : pos + SUEF_ENTRY_SIZE]
        )
        if size == 0 or off > toc_offset or size > toc_offset - off:
            raise ValueError(f"Corrupt SUEF slice #{i}: range [{off}, {off + size}) exceeds TOC offset")
        for r_start, r_end in ranges:
            if off < r_end and r_start < off + size:
                raise ValueError(f"Corrupt SUEF slice #{i}: overlaps another slice range")
        ranges.append((off, off + size))
        actual = hashlib.sha256(data[off : off + size]).digest()
        if actual != digest:
            raise ValueError(f"SUEF slice #{i} SHA-256 verification failed")
        os_name = ID_TO_OS.get(os_id, f"os_{os_id}")
        arch = ID_TO_ARCH.get(arch_id, f"arch_{arch_id}")
        tgt = f"{os_name}-{arch}"
        if tgt in seen_targets:
            raise ValueError(f"Duplicate SUEF slice target '{tgt}'")
        seen_targets.add(tgt)
        slices.append(
            SuefSlice(
                os_name=os_name,
                arch=arch,
                flags=flags,
                offset=off,
                size=size,
                sha256=digest.hex(),
            )
        )
    return slices


def extract_slice(data: bytes, target: str) -> bytes:
    """Extract and verify the native binary slice for the requested '<os>-<arch>' target."""
    slices = parse_suef(data)
    for sl in slices:
        if sl.target == target:
            return data[sl.offset : sl.offset + sl.size]
    available = ", ".join(sl.target for sl in slices)
    raise ValueError(f"SUEF binary has no slice for target '{target}' (available: {available})")


def host_target() -> str:
    sys_name = platform.system().lower()
    mach = platform.machine().lower()
    arch_map = {"amd64": "x86_64", "x86_64": "x86_64", "aarch64": "arm64", "arm64": "arm64", "riscv64": "riscv64"}
    return f"{sys_name}-{arch_map.get(mach, mach)}"


def run_suef_in_memory(path: Path, args: list[str] | None = None, *, capture: bool = False) -> subprocess.CompletedProcess[Any] | int:
    """Execute the matching native Linux slice of a SUEF binary directly from RAM via memfd_create.

    Zero temporary files are written to disk.
    """
    raw = path.read_bytes()
    target = host_target()
    payload = extract_slice(raw, target)
    if not hasattr(os, "memfd_create"):
        raise RuntimeError("memfd_create is only supported on Linux kernels >= 3.17")
    fd = os.memfd_create("strata_suef", os.MFD_CLOEXEC)
    try:
        view = memoryview(payload)
        written = 0
        while written < len(payload):
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("Short write to memfd")
            written += n
        fd_path = f"/proc/self/fd/{fd}"
        cmd = [fd_path, *(args or [])]
        if capture:
            return subprocess.run(cmd, capture_output=True, text=True, check=False, pass_fds=(fd,))
        cp = subprocess.run(cmd, check=False, pass_fds=(fd,))
        return cp.returncode
    finally:
        os.close(fd)
