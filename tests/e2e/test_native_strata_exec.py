from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    src_path = str(ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_native_strata_exec_unit_tests_mutate_and_verify() -> None:
    res = _run_cli("test", "tools/strata_exec.core")
    assert res.returncode == 0, res.stderr + res.stdout
    assert "PASS FIPS 180-4 SHA-256" in res.stdout
    assert "PASS @mutate(100) fn _suef_bounds_ok" in res.stdout

    ver = _run_cli("verify", "--json", "tools/strata_exec.core")
    assert ver.returncode == 0, ver.stderr + ver.stdout
    rep = json.loads(ver.stdout)
    assert rep["passed"] is True
    assert rep["wx_elf64"]["passed"] is True
    assert rep["wx_elf64"]["rwx_segments"] == 0
    assert rep["reproducible"]["passed"] is True


def test_native_strata_exec_runs_inspects_forwards_args_and_detects_tampering(tmp_path: Path) -> None:
    loader = tmp_path / "strata-exec"
    b_loader = _run_cli("build", "tools/strata_exec.core", "-o", str(loader))
    assert b_loader.returncode == 0, b_loader.stderr + b_loader.stdout
    assert loader.stat().st_size < 32768

    # 1. Build a SUEF v1 universal binary that echoes CLI arguments
    arg_src = tmp_path / "arg_echo.core"
    arg_src.write_text(
        'n = os.argc()\n'
        'print(n)\n'
        'if n > 1 {\n'
        '    a1 = os.argv(1)\n'
        '    print(a1)\n'
        '}\n'
        'exit(0)\n',
        encoding="utf-8",
    )
    univ = tmp_path / "arg_echo.exe"
    b_univ = _run_cli("build", "--target", "universal-x86_64", str(arg_src), "-o", str(univ))
    assert b_univ.returncode == 0, b_univ.stderr + b_univ.stdout

    # 2. Native --inspect JSON matches Python strata inspect --json
    py_insp = _run_cli("inspect", "--json", str(univ))
    assert py_insp.returncode == 0, py_insp.stderr
    py_data = json.loads(py_insp.stdout)

    nat_insp = subprocess.run([str(loader), "--inspect", str(univ)], capture_output=True, text=True, check=False)
    assert nat_insp.returncode == 0, nat_insp.stderr + nat_insp.stdout
    nat_data = json.loads(nat_insp.stdout)
    assert nat_data["ok"] is True
    assert nat_data["format"] == "SUEF"
    assert nat_data["version"] == 1
    assert len(nat_data["slices"]) == len(py_data["slices"])
    for nsl, psl in zip(nat_data["slices"], py_data["slices"]):
        assert nsl["target"] == psl["target"]
        assert nsl["offset"] == psl["offset"]
        assert nsl["size"] == psl["size"]
        assert nsl["sha256"] == psl["sha256"]
        assert nsl["sha256_ok"] is True

    # 3. Native execution via memfd_create + execveat forwards CLI arguments cleanly
    run_res = subprocess.run([str(loader), str(univ), "hello-strata"], capture_output=True, text=True, check=False)
    assert run_res.returncode == 0, run_res.stderr + run_res.stdout
    lines = [ln.strip() for ln in run_res.stdout.strip().splitlines()]
    assert lines == ["2", "hello-strata"]

    # 4. Tamper detection: flipping 1 byte inside the Linux ELF64 slice MUST fail SHA-256 verification
    tampered = tmp_path / "tampered.exe"
    raw = bytearray(univ.read_bytes())
    linux_slice = next(s for s in py_data["slices"] if s["target"] == "linux-x86_64")
    raw[linux_slice["offset"] + 16] ^= 0xFF
    tampered.write_bytes(bytes(raw))

    bad_run = subprocess.run([str(loader), str(tampered)], capture_output=True, text=True, check=False)
    assert bad_run.returncode != 0
    err_json = json.loads(bad_run.stderr)
    assert err_json["ok"] is False
    assert "SHA-256" in err_json["error"]
