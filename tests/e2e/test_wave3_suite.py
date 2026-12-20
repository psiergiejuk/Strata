from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WAVE3_PROJECTS = [
    ROOT / "suite" / "platform" / "universal_cli",
    ROOT / "suite" / "quality" / "json_fuzz",
    ROOT / "suite" / "quality" / "contract_fortress",
    ROOT / "suite" / "gui" / "notes_app",
    ROOT / "suite" / "toolchain" / "agent_challenge",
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


def test_wave3_platform_quality_gui_and_agent_suite_pass() -> None:
    for proj in WAVE3_PROJECTS:
        # 1. check --json
        c_res = _run_cli("check", "--json", cwd=proj)
        assert c_res.returncode == 0, f"{proj.name} check failed:\n{c_res.stdout}\n{c_res.stderr}"
        assert json.loads(c_res.stdout)["ok"] is True

        # 2. test --json (native tests + @mutate(100))
        t_res = _run_cli("test", "--json", cwd=proj)
        assert t_res.returncode == 0, f"{proj.name} test failed:\n{t_res.stdout}\n{t_res.stderr}"
        t_data = json.loads(t_res.stdout)
        assert t_data["ok"] is True
        assert all(m["mutation_score"] == 100.0 for m in t_data["mutations"])

        # 3. verify --json (W^X, contracts, reproducible SHA-256)
        v_res = _run_cli("verify", "--json", cwd=proj)
        assert v_res.returncode == 0, f"{proj.name} verify failed:\n{v_res.stdout}\n{v_res.stderr}"
        v_data = json.loads(v_res.stdout)
        assert v_data["passed"] is True
        assert v_data["wx_elf64"]["rwx_segments"] == 0
        assert v_data["reproducible"]["passed"] is True

        # 4. run
        r_res = _run_cli("run", cwd=proj)
        assert r_res.returncode == 0, f"{proj.name} run failed:\n{r_res.stdout}\n{r_res.stderr}"
        if proj.name == "notes_app":
            dump = json.loads(r_res.stdout)
            assert dump["schema"] == "strata.ui.dump.v1"
            assert len(dump["widgets"]) == 6
        elif proj.name == "json_fuzz":
            assert "STRATA_JSON_FUZZ cases=200" in r_res.stdout
        elif proj.name == "contract_fortress":
            assert "STRATA_CONTRACT_FORTRESS score=37" in r_res.stdout
        elif proj.name == "universal_cli":
            assert "STRATA_UNIVERSAL_CLI" in r_res.stdout
        elif proj.name == "agent_challenge":
            assert "STRATA_AGENT_CHALLENGE filled=128 alarms=100" in r_res.stdout

    # 5. Full Agent + SUEF Universal Binary loop on `agent_challenge`
    agent_dir = ROOT / "suite" / "toolchain" / "agent_challenge"
    try:
        xr = _run_cli("xray", "--json", cwd=agent_dir)
        assert xr.returncode == 0
        assert json.loads(xr.stdout)["ok"] is True

        bld = _run_cli("build", "--json", cwd=agent_dir)
        assert bld.returncode == 0, bld.stdout + bld.stderr
        bdata = json.loads(bld.stdout)
        assert bdata["ok"] is True
        assert bdata["target"] == "universal-x86_64"
        univ_bin = Path(bdata["artifacts"][0]["path"])
        assert univ_bin.is_file()

        insp = _run_cli("inspect", "--json", str(univ_bin), cwd=agent_dir)
        assert insp.returncode == 0
        idata = json.loads(insp.stdout)
        assert [s["target"] for s in idata["slices"]] == ["windows-x86_64", "linux-x86_64"]

        ex = _run_cli("exec", str(univ_bin), cwd=agent_dir)
        assert ex.returncode == 0, ex.stderr
        assert "STRATA_AGENT_CHALLENGE filled=128 alarms=100" in ex.stdout
    finally:
        _run_cli("clean", "--json", cwd=agent_dir)
