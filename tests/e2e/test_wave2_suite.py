from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WAVE2_PROJECTS = [
    ROOT / "suite" / "applications" / "csv_analytics",
    ROOT / "suite" / "applications" / "log_analyzer",
    ROOT / "suite" / "applications" / "mini_kv_db",
    ROOT / "suite" / "concurrency" / "thread_pool",
    ROOT / "suite" / "concurrency" / "ipc_pipeline",
]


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


def test_wave2_applications_and_concurrency_suite_pass_tests_mutate_verify_and_run() -> None:
    expected_markers = {
        "csv_analytics": "STRATA_CSV_REPORT rows=4096",
        "log_analyzer": "STRATA_LOG_REPORT total=8 info=3 warn=2 error=2 fatal=1",
        "mini_kv_db": "STRATA_KV_DB keys=249 misses=11 sum=313250",
        "thread_pool": "STRATA_THREAD_POOL workers=4 items=40000 sum=660000",
        "ipc_pipeline": "STRATA_IPC_PIPELINE processes=2 items=2000 sum=6005000",
    }
    for proj in WAVE2_PROJECTS:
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

        r_res = _run_cli("run", cwd=proj)
        assert r_res.returncode == 0, f"{proj.name} run failed:\n{r_res.stdout}\n{r_res.stderr}"
        assert expected_markers[proj.name] in r_res.stdout, f"{proj.name}: got {r_res.stdout!r}"
