from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
IPC_DEMO = REPO_ROOT / "examples" / "ipc_demo.core"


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


def test_std_ipc_multiprocess_multithread_and_mutate_tests_pass():
    cp = _run_cli("test", str(IPC_DEMO))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    assert "PASS Shared memory ring buffer FIFO" in cp.stdout
    assert "PASS Two OS processes exchange 5,000 messages over 256-slot shared memory ring" in cp.stdout
    assert "PASS Two OS threads exchange 2,000 messages over shared memory ring" in cp.stdout
    assert "PASS @mutate(100) fn checksum_step: 100.0%" in cp.stdout


def test_std_ipc_verify_windows_pe64_and_suef_universal(tmp_path: Path):
    ver = _run_cli("verify", "--json", str(IPC_DEMO))
    assert ver.returncode == 0, f"stdout={ver.stdout}\nstderr={ver.stderr}"
    vdata = json.loads(ver.stdout)
    assert vdata["passed"] is True
    assert vdata["wx_elf64"]["passed"] is True
    assert vdata["reproducible"]["passed"] is True

    win_exe = tmp_path / "ipc_win.exe"
    cp_win = _run_cli("build", "--target", "windows-x86_64", str(IPC_DEMO), "-o", str(win_exe))
    assert cp_win.returncode == 0, f"stdout={cp_win.stdout}\nstderr={cp_win.stderr}"
    pe = win_exe.read_bytes()
    assert pe[:2] == b"MZ"
    for sym in (
        b"KERNEL32.dll\x00",
        b"CreateFileMappingA\x00",
        b"MapViewOfFile\x00",
        b"UnmapViewOfFile\x00",
        b"CreateThread\x00",
        b"WaitForSingleObject\x00",
    ):
        assert sym in pe, f"Missing expected KERNEL32 IPC import {sym!r}"

    univ = tmp_path / "ipc_univ.exe"
    cp_univ = _run_cli("build", "--target", "universal-x86_64", str(IPC_DEMO), "-o", str(univ))
    assert cp_univ.returncode == 0, f"stdout={cp_univ.stdout}\nstderr={cp_univ.stderr}"
    run = _run_cli("exec", str(univ))
    assert run.returncode == 0, f"rc={run.returncode} stderr={run.stderr}"
    assert "STRATA IPC Ring Buffer OK: sent=2000 sum=2001000" in run.stdout
