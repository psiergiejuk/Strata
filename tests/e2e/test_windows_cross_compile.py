from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def wine_prefix(tmp_path_factory: pytest.TempPathFactory) -> Path:
    prefix = tmp_path_factory.mktemp("strata_wine")
    try:
        yield prefix
    finally:
        shutil.rmtree(prefix, ignore_errors=True)


def _run_wine(exe: Path, prefix: Path) -> subprocess.CompletedProcess[str] | None:
    wine = shutil.which("wine64") or shutil.which("wine")
    if not wine:
        return None
    env = dict(os.environ)
    env["WINEPREFIX"] = str(prefix)
    env["WINEDEBUG"] = "-all"
    env["WINEDLLOVERRIDES"] = "mscoree,mshtml="
    out_file = exe.with_suffix(".stdout.txt")
    err_file = exe.with_suffix(".stderr.txt")
    with out_file.open("w", encoding="utf-8") as fout, err_file.open("w", encoding="utf-8") as ferr:
        proc = subprocess.run([wine, str(exe)], env=env, stdout=fout, stderr=ferr, check=False, timeout=30)
    return subprocess.CompletedProcess(
        args=proc.args,
        returncode=proc.returncode,
        stdout=out_file.read_text(encoding="utf-8", errors="replace"),
        stderr=err_file.read_text(encoding="utf-8", errors="replace"),
    )


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _assert_valid_pe64_wx(exe_bytes: bytes) -> None:
    assert exe_bytes[:2] == b"MZ"
    pe_off = struct.unpack_from("<I", exe_bytes, 0x3C)[0]
    assert exe_bytes[pe_off : pe_off + 4] == b"PE\x00\x00"
    machine, num_sections = struct.unpack_from("<HH", exe_bytes, pe_off + 4)
    assert machine == 0x8664  # IMAGE_FILE_MACHINE_AMD64
    opt_hdr_size = struct.unpack_from("<H", exe_bytes, pe_off + 20)[0]
    magic = struct.unpack_from("<H", exe_bytes, pe_off + 24)[0]
    assert magic == 0x020B  # PE32+
    # Verify W^X: no section has both IMAGE_SCN_MEM_EXECUTE (0x20000000) and IMAGE_SCN_MEM_WRITE (0x80000000)
    sec_off = pe_off + 24 + opt_hdr_size
    for i in range(num_sections):
        chars = struct.unpack_from("<I", exe_bytes, sec_off + i * 40 + 36)[0]
        assert not ((chars & 0x20000000) and (chars & 0x80000000)), f"Section {i} is RWX!"


def test_cross_compile_windows_pe64_hello_and_math(tmp_path: Path, wine_prefix: Path):
    src = tmp_path / "win_hello.core"
    src.write_text(
        "fn fib(n: i64) -> i64 {\n"
        "  if n <= 1 {\n"
        "    return n\n"
        "  }\n"
        "  return fib(n - 1) + fib(n - 2)\n"
        "}\n"
        'print("Hello Windows from STRATA!")\n'
        "r = fib(10)\n"
        "print(r)\n"
        "exit(r - 13)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "win_hello.exe"
    cp = _run_cli("build", "--target", "windows-x86_64", str(src), "-o", str(exe))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    _assert_valid_pe64_wx(exe.read_bytes())

    run = _run_wine(exe, wine_prefix)
    if run is not None:
        # fib(10) = 55; exit(55 - 13) = 42
        assert run.returncode == 42, f"stdout={run.stdout}\nstderr={run.stderr}"
        assert "Hello Windows from STRATA!" in run.stdout
        assert "55" in run.stdout


def test_cross_compile_windows_pe64_soa_table_and_result(tmp_path: Path, wine_prefix: Path):
    src = tmp_path / "win_soa.core"
    src.write_text(
        "enum Err {\n"
        "  Fail\n"
        "}\n"
        "fn check(v: i64) -> Result<i64, Err> {\n"
        "  if v <= 0 {\n"
        "    return Err(Err.Fail)\n"
        "  }\n"
        "  return Ok(v)\n"
        "}\n"
        "table t[8] {\n"
        "  a: i64\n"
        "  b: i64\n"
        "}\n"
        "for i in 0..8 {\n"
        "  t.a[i] = i * 10\n"
        "  t.b[i] = 45\n"
        "}\n"
        "cnt = t.count(a > b)\n"
        "match check(cnt) {\n"
        "  Ok(v) { exit(v + 40) }\n"
        "  Err(e) { exit(1) }\n"
        "}\n",
        encoding="utf-8",
    )
    exe = tmp_path / "win_soa.exe"
    cp = _run_cli("build", "--target", "windows-x86_64", str(src), "-o", str(exe))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    _assert_valid_pe64_wx(exe.read_bytes())

    run = _run_wine(exe, wine_prefix)
    if run is not None:
        # a: 0,10,20,30,40,50,60,70 -> >45: 3 -> exit 43
        assert run.returncode == 43, f"stdout={run.stdout}\nstderr={run.stderr}"
