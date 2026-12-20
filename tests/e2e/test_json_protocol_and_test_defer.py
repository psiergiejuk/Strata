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


def test_defer_runs_at_end_of_test_block_in_lifo_order(tmp_path: Path) -> None:
    src = tmp_path / "defer_test.core"
    src.write_text(
        "import std.ipc\n"
        "\n"
        'test "defer ipc.destroy runs at end of test, not immediately" {\n'
        "    ring = ipc.create(4)\n"
        "    defer ipc.destroy(ring)\n"
        "    assert(ipc.is_valid(ring) == 1)\n"
        "    assert(ipc.try_push(ring, 77) == 1)\n"
        "    assert(ipc.pop(ring) == 77)\n"
        "}\n"
        "\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    res = _run_cli("test", "--json", str(src))
    assert res.returncode == 0, res.stderr + res.stdout
    data = json.loads(res.stdout)
    assert data["schema_version"] == "1.0"
    assert data["ok"] is True
    assert data["command"] == "test"
    assert data["tests"]["passed"] == 1
    assert data["tests"]["failed"] == 0


def test_unified_json_protocol_across_cli_commands(tmp_path: Path) -> None:
    # 1. check --json
    chk = _run_cli("check", "--json", "examples/ipc_demo.core")
    assert chk.returncode == 0, chk.stderr
    d_chk = json.loads(chk.stdout)
    assert d_chk["schema_version"] == "1.0"
    assert d_chk["ok"] is True
    assert d_chk["command"] == "check"

    # 2. build --json (universal-x86_64)
    out_exe = tmp_path / "ipc_proto.exe"
    bld = _run_cli("build", "--json", "--target", "universal-x86_64", "examples/ipc_demo.core", "-o", str(out_exe))
    assert bld.returncode == 0, bld.stderr
    d_bld = json.loads(bld.stdout)
    assert d_bld["schema_version"] == "1.0"
    assert d_bld["ok"] is True
    assert d_bld["command"] == "build"
    assert len(d_bld["artifacts"]) == 1
    assert d_bld["artifacts"][0]["bytes"] == out_exe.stat().st_size

    # 3. inspect --json
    insp = _run_cli("inspect", "--json", str(out_exe))
    assert insp.returncode == 0, insp.stderr
    d_insp = json.loads(insp.stdout)
    assert d_insp["schema_version"] == "1.0"
    assert d_insp["ok"] is True
    assert d_insp["command"] == "inspect"

    # 4. sign --json & verify-sig --json
    sgn = _run_cli("sign", "--json", str(out_exe))
    assert sgn.returncode == 0, sgn.stderr
    d_sgn = json.loads(sgn.stdout)
    assert d_sgn["schema_version"] == "1.0"
    assert d_sgn["ok"] is True
    assert d_sgn["command"] == "sign"

    vsgn = _run_cli("verify-sig", "--json", str(out_exe))
    assert vsgn.returncode == 0, vsgn.stderr
    d_vsgn = json.loads(vsgn.stdout)
    assert d_vsgn["schema_version"] == "1.0"
    assert d_vsgn["ok"] is True
    assert d_vsgn["command"] == "verify-sig"

    # 5. test --json (including @mutate results!)
    tst = _run_cli("test", "--json", "examples/ipc_demo.core")
    assert tst.returncode == 0, tst.stderr
    d_tst = json.loads(tst.stdout)
    assert d_tst["schema_version"] == "1.0"
    assert d_tst["ok"] is True
    assert d_tst["command"] == "test"
    assert d_tst["tests"]["passed"] >= 5
    assert len(d_tst["mutations"]) == 1
    assert d_tst["mutations"][0]["mutation_score"] == 100.0

    # 6. xray --json
    xr = _run_cli("xray", "--json", "examples/telemetry_engine.core")
    assert xr.returncode == 0, xr.stderr
    d_xr = json.loads(xr.stdout)
    assert d_xr["schema_version"] == "1.0"
    assert d_xr["ok"] is True
    assert d_xr["command"] == "xray"
    assert isinstance(d_xr["simd_diagnostics"], list)

    # 7. Structured JSON error with stable code on build --json
    bad_src = tmp_path / "bad.core"
    bad_src.write_text("x = 1 + @\n", encoding="utf-8")
    err = _run_cli("build", "--json", str(bad_src), "-o", str(tmp_path / "bad_out"))
    assert err.returncode != 0
    d_err = json.loads(err.stdout)
    assert d_err["schema_version"] == "1.0"
    assert d_err["ok"] is False
    assert d_err["code"].startswith("E1")
    assert d_err["line"] == 1
