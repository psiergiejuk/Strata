from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from strata.pipeline import compile_all_layers

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def test_strata_features_manifest_json():
    proc = _run_cli("features")
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["language"] == "STRATA"
    assert data["target"] == "linux-x86_64"
    feats = data["features"]
    assert feats["enums"] is True
    assert feats["result_type"] is True
    assert feats["try_operator"] is True
    assert feats["soa_fusion"] is True
    assert feats["wx_elf64"] is True
    assert feats["effect_pure"] is True
    assert feats["effect_no_syscall"] is True
    assert feats["generics"] is False
    assert feats["garbage_collector"] is False
    assert "std.math" in data["stdlib"]
    assert "std.os" in data["stdlib"]
    assert "std.net" in data["stdlib"]


def test_strata_check_json_success():
    proc = _run_cli("check", "--json", str(REPO_ROOT / "examples" / "telemetry_engine.core"))
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["success"] is True
    assert data["file"] == "telemetry_engine.core"
    assert "analyze_batch" in data["functions"]
    assert data["simd_vectorized"] >= 1
    assert "analyze_batch" in data["result_functions"]


def test_strata_check_json_error_payload(tmp_path: Path):
    bad = tmp_path / "bad_pure.core"
    bad.write_text(
        "@pure\n"
        "fn oops() -> i64 {\n"
        '  print("no")\n'
        "  return 0\n"
        "}\n"
        "exit(oops())\n",
        encoding="utf-8",
    )
    proc = _run_cli("check", "--json", str(bad))
    assert proc.returncode != 0
    data = json.loads(proc.stdout)
    assert data["success"] is False
    assert data["error_type"] == "ContractError"
    assert data["layer"] == "core3"
    assert data["file"] == "bad_pure.core"
    assert data["line"] == 2
    assert "@pure" in data["message"]


def test_all_examples_compile_cleanly():
    examples = sorted((REPO_ROOT / "examples").glob("*.core"))
    assert len(examples) >= 15
    for ex in examples:
        src = ex.read_text(encoding="utf-8")
        layers = compile_all_layers(src, filename=ex.name, base_dir=ex.parent)
        assert layers["core0"]["instructions"], f"{ex.name} produced empty machine code"
