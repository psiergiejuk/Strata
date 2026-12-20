from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PERF_DIR = ROOT / "suite" / "performance"


def _run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    src_path = str(ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_wave1_performance_suite_projects_pass_tests_mutate_and_verify() -> None:
    projects = sorted(p for p in PERF_DIR.iterdir() if p.is_dir() and (p / "strata.toml").exists())
    assert [p.name for p in projects] == ["hash_table", "matmul", "memory_bw", "soa_vs_aos", "sorting"]

    for proj in projects:
        t_res = _run_cli("test", "--json", cwd=proj)
        assert t_res.returncode == 0, f"{proj.name} test failed:\n{t_res.stdout}\n{t_res.stderr}"
        t_data = json.loads(t_res.stdout)
        assert t_data["ok"] is True
        assert all(m["mutation_score"] == 100.0 for m in t_data["mutations"])

        v_res = _run_cli("verify", "--json", cwd=proj)
        assert v_res.returncode == 0, f"{proj.name} verify failed:\n{v_res.stdout}\n{v_res.stderr}"
        v_data = json.loads(v_res.stdout)
        assert v_data["passed"] is True
        assert v_data["wx_elf64"]["rwx_segments"] == 0
        assert v_data["reproducible"]["passed"] is True
