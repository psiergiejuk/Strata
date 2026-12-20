from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from strata.backend.pe64 import STRATA_UNIVERSAL_MAGIC, emit_pe64
from strata.backend.suef import extract_slice, parse_suef

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    src_path = str(REPO_ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _assert_valid_pe64_wx(pe: bytes, *, expect_universal_magic: bool = False) -> None:
    assert pe[0:2] == b"MZ"
    e_lfanew = struct.unpack_from("<I", pe, 0x3C)[0]
    if expect_universal_magic:
        assert e_lfanew == 0x50
        assert pe[0x40:0x48] == STRATA_UNIVERSAL_MAGIC
    assert pe[e_lfanew : e_lfanew + 4] == b"PE\x00\x00"
    machine, num_sections = struct.unpack_from("<HH", pe, e_lfanew + 4)
    assert machine == 0x8664
    opt_off = e_lfanew + 24
    opt_magic = struct.unpack_from("<H", pe, opt_off)[0]
    assert opt_magic == 0x020B
    dll_chars = struct.unpack_from("<H", pe, opt_off + 70)[0]
    assert dll_chars & 0x0100, "PE64 missing NX_COMPAT (W^X)"
    sec_off = opt_off + 240
    for i in range(num_sections):
        chars = struct.unpack_from("<I", pe, sec_off + i * 40 + 36)[0]
        assert not ((chars & 0x20000000) and (chars & 0x80000000)), "W^X violation in PE64 section"


def test_pe64_multi_dll_selective_imports():
    # Minimal console program only referencing ExitProcess should NOT pull USER32.dll or GDI32.dll
    code = b"\xff\x15\x00\x00\x00\x00"
    pe_console = emit_pe64(code, [], [], [(2, ".iat.ExitProcess")])
    _assert_valid_pe64_wx(pe_console)
    assert b"KERNEL32.dll\x00" in pe_console
    assert b"USER32.dll\x00" not in pe_console
    assert b"GDI32.dll\x00" not in pe_console

    # GUI program referencing USER32 + GDI32 emits all 3 DLL import descriptors cleanly
    code3 = code * 3
    pe_gui = emit_pe64(
        code3,
        [],
        [],
        [
            (2, ".iat.ExitProcess"),
            (8, ".iat.CreateWindowExA"),
            (14, ".iat.StretchDIBits"),
        ],
    )
    _assert_valid_pe64_wx(pe_gui)
    assert b"KERNEL32.dll\x00" in pe_gui
    assert b"USER32.dll\x00" in pe_gui
    assert b"GDI32.dll\x00" in pe_gui


def test_windows_pe64_runtime_parity_build(tmp_path: Path):
    """Verify table/VirtualFree, string interpolation, slices, monotonic_ns, sleep_ms, and file I/O compile to W^X PE64."""
    src = tmp_path / "win_parity.core"
    src.write_text(
        "import std.time\n"
        "fn main() -> i64 {\n"
        "  table items[4] {\n"
        "    v: i64\n"
        "  }\n"
        "  items.v[0] = 10\n"
        "  items.v[1] = 32\n"
        "  total = items.v[0] + items.v[1]\n"
        '  print("total={total}")\n'
        "  t0 = time.monotonic_ns()\n"
        "  time.sleep_ms(1)\n"
        "  t1 = time.monotonic_ns()\n"
        "  buf tmp[16]\n"
        '  fd = file_open("out.txt", 1)\n'
        "  if fd >= 0 {\n"
        "    w = file_write_buf(fd, tmp, 4)\n"
        "    file_close(fd)\n"
        "  }\n"
        '  rfd = file_open("out.txt", 0)\n'
        "  if rfd >= 0 {\n"
        "    n = file_read(rfd, tmp, 4)\n"
        "    file_close(rfd)\n"
        "  }\n"
        "  if t1 >= t0 {\n"
        "    return total\n"
        "  }\n"
        "  return 0\n"
        "}\n"
        "table top_items[4] {\n"
        "  v: i64\n"
        "}\n"
        "top_items.v[0] = main()\n"
        "exit(top_items.v[0])\n",
        encoding="utf-8",
    )
    exe = tmp_path / "win_parity.exe"
    cp = _run_cli("build", "--target", "windows-x86_64", str(src), "-o", str(exe))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    pe = exe.read_bytes()
    _assert_valid_pe64_wx(pe)
    for fn_name in (b"VirtualAlloc", b"VirtualFree", b"GetTickCount64", b"Sleep", b"CreateFileA", b"ReadFile", b"WriteFile", b"CloseHandle", b"ExitProcess"):
        assert fn_name in pe, f"Missing expected KERNEL32 import {fn_name!r}"


def test_suef_universal_binary_build_inspect_and_exec_linux(tmp_path: Path):
    src = tmp_path / "univ_demo.core"
    src.write_text(
        "fn fib(n: i64) -> i64 {\n"
        "  if n <= 1 {\n"
        "    return n\n"
        "  }\n"
        "  return fib(n - 1) + fib(n - 2)\n"
        "}\n"
        "table vals[4] {\n"
        "  x: i64\n"
        "}\n"
        "vals.x[0] = fib(10)\n"
        "r = vals.x[0]\n"
        'print("SUEF universal r={r}")\n'
        "exit(r - 13)\n",
        encoding="utf-8",
    )
    univ = tmp_path / "univ_demo.exe"
    cp = _run_cli("build", "--target", "universal-x86_64", str(src), "-o", str(univ))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"

    raw = univ.read_bytes()
    _assert_valid_pe64_wx(raw, expect_universal_magic=True)

    # Inspect via CLI JSON
    insp = _run_cli("inspect", "--json", str(univ))
    assert insp.returncode == 0, insp.stderr
    meta = json.loads(insp.stdout)
    assert meta["format"] == "SUEF"
    assert meta["version"] == 1
    targets = {sl["target"] for sl in meta["slices"]}
    assert targets == {"windows-x86_64", "linux-x86_64"}

    # Embedded Linux slice is a valid ELF64
    elf_slice = extract_slice(raw, "linux-x86_64")
    assert elf_slice[:4] == b"\x7fELF"

    # Execute universal binary directly from RAM on Linux via memfd_create!
    run = _run_cli("exec", str(univ))
    assert run.returncode == 42, f"rc={run.returncode} stdout={run.stdout!r} stderr={run.stderr!r}"
    assert "SUEF universal r=55" in run.stdout

    # Tamper detection: flipping 1 byte inside the ELF slice must fail SHA-256 check
    tampered = bytearray(raw)
    lin_meta = [sl for sl in meta["slices"] if sl["target"] == "linux-x86_64"][0]
    tampered[lin_meta["offset"] + 8] ^= 0xFF
    with pytest.raises(ValueError, match="SHA-256"):
        parse_suef(bytes(tampered))


def test_build_target_all_emits_linux_and_windows(tmp_path: Path):
    src = tmp_path / "dual.core"
    src.write_text('print("dual target")\nexit(0)\n', encoding="utf-8")
    out_base = tmp_path / "dual_app"
    cp = _run_cli("build", "--target", "all", str(src), "-o", str(out_base))
    assert cp.returncode == 0, cp.stderr
    lin_bin = tmp_path / "dual_app"
    win_bin = tmp_path / "dual_app.exe"
    assert lin_bin.exists()
    assert win_bin.exists()
    assert lin_bin.read_bytes()[:4] == b"\x7fELF"
    _assert_valid_pe64_wx(win_bin.read_bytes())

    run = subprocess.run([str(lin_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 0
    assert run.stdout == "dual target\n"
