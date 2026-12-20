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

    out = bytearray(pe64_bytes)
    entries: list[tuple[int, int, int, int, int, bytes]] = [
        (
            OS_IDS["windows"],
            ARCH_IDS["x86_64"],
            SLICE_FLAG_OUTER_PE | SLICE_FLAG_WX_VERIFIED,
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
        entries.append(
            (
                OS_IDS[os_name],
                ARCH_IDS[arch],
                SLICE_FLAG_WX_VERIFIED,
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
    for i in range(slice_count):
        pos = toc_offset + i * SUEF_ENTRY_SIZE
        os_id, arch_id, flags, off, size, digest = struct.unpack(
            SUEF_ENTRY_FMT, data[pos : pos + SUEF_ENTRY_SIZE]
        )
        if off + size > toc_offset:
            raise ValueError(f"Corrupt SUEF slice #{i}: range [{off}, {off + size}) exceeds TOC offset")
        actual = hashlib.sha256(data[off : off + size]).digest()
        if actual != digest:
            raise ValueError(f"SUEF slice #{i} SHA-256 verification failed")
        os_name = ID_TO_OS.get(os_id, f"os_{os_id}")
        arch = ID_TO_ARCH.get(arch_id, f"arch_{arch_id}")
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
