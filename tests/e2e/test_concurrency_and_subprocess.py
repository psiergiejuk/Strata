from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONC_DEMO = REPO_ROOT / "examples" / "concurrency_demo.core"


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


def test_concurrency_native_tests_pass():
    """Runs all 4 native tests: hardware atomics, 4 OS threads (40k atomic ops), subprocess, and fork+wait."""
    cp = _run_cli("test", str(CONC_DEMO))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    assert cp.stdout.count("PASS ") == 4
    assert "PASS Hardware lock-free atomics" in cp.stdout
    assert "PASS 4 concurrent OS threads increment shared atomic counter 40,000 times" in cp.stdout
    assert "PASS Subprocess execution returns exact child exit codes" in cp.stdout
    assert "PASS Multiprocessing fork + wait returns child exit code" in cp.stdout


def test_concurrency_windows_pe64_and_suef_universal(tmp_path: Path):
    """Verify threads + atomics + subprocess cross-compile to W^X Windows PE32+ and SUEF v1 universal binary."""
    win_exe = tmp_path / "conc_win.exe"
    cp_win = _run_cli("build", "--target", "windows-x86_64", str(CONC_DEMO), "-o", str(win_exe))
    assert cp_win.returncode == 0, f"stdout={cp_win.stdout}\nstderr={cp_win.stderr}"
    pe = win_exe.read_bytes()
    assert pe[:2] == b"MZ"
    for sym in (
        b"KERNEL32.dll\x00",
        b"CreateThread\x00",
        b"WaitForSingleObject\x00",
        b"CreateProcessA\x00",
        b"GetExitCodeProcess\x00",
        b"VirtualAlloc\x00",
        b"VirtualFree\x00",
        b"CloseHandle\x00",
    ):
        assert sym in pe, f"Missing expected KERNEL32 concurrency import {sym!r}"
    assert b"USER32.dll\x00" not in pe

    univ = tmp_path / "conc_univ.exe"
    cp_univ = _run_cli("build", "--target", "universal-x86_64", str(CONC_DEMO), "-o", str(univ))
    assert cp_univ.returncode == 0, f"stdout={cp_univ.stdout}\nstderr={cp_univ.stderr}"

    insp = _run_cli("inspect", "--json", str(univ))
    assert insp.returncode == 0, insp.stderr
    meta = json.loads(insp.stdout)
    assert {sl["target"] for sl in meta["slices"]} == {"windows-x86_64", "linux-x86_64"}

    run = _run_cli("exec", str(univ))
    assert run.returncode == 0, f"rc={run.returncode} stderr={run.stderr}"
    assert "Threads done: r1=10000 r2=10000 atomic_total=10000 subprocess_rc=7" in run.stdout
