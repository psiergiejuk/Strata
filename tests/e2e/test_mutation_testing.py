from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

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


def test_strata_mutate_kills_all_mutants_with_strong_tests(tmp_path: Path):
    src = tmp_path / "strong.core"
    src.write_text(
        "fn clamp_positive(x: i64, limit: i64) -> i64 {\n"
        "  if x <= 0 {\n"
        "    return 0\n"
        "  }\n"
        "  if x >= limit {\n"
        "    return limit\n"
        "  }\n"
        "  return x + 1\n"
        "}\n"
        'test "boundary and interior tests kill every mutant" {\n'
        "  assert(clamp_positive(-5, 10) == 0)\n"
        "  assert(clamp_positive(0, 10) == 0)\n"
        "  assert(clamp_positive(1, 10) == 2)\n"
        "  assert(clamp_positive(10, 10) == 10)\n"
        "  assert(clamp_positive(15, 10) == 10)\n"
        "}\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    cp = _run_cli("mutate", "--json", "--min-score", "100", str(src))
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    rep = json.loads(cp.stdout)
    assert rep["mutants_tested"] >= 3
    assert rep["survived"] == 0
    assert rep["mutation_score"] == 100.0


def test_strata_mutate_detects_weak_tests_and_reports_survivor(tmp_path: Path):
    src = tmp_path / "weak.core"
    src.write_text(
        "fn is_adult(age: i64) -> i64 {\n"
        "  if age >= 18 {\n"
        "    return 1\n"
        "  }\n"
        "  return 0\n"
        "}\n"
        'test "weak test misses exact boundary 18" {\n'
        "  assert(is_adult(10) == 0)\n"
        "  assert(is_adult(25) == 1)\n"
        "}\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    cp = _run_cli("mutate", "--json", "--min-score", "100", str(src))
    # Must fail --min-score 100 because `>=` -> `>` mutant survives!
    assert cp.returncode == 1, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    rep = json.loads(cp.stdout)
    assert rep["survived"] == 1
    assert rep["survivors"][0]["kind"] == "CmpOp"
    assert rep["survivors"][0]["original"] == ">="
    assert rep["survivors"][0]["mutated"] == ">"


def test_language_level_mutate_annotation_enforced_in_strata_test(tmp_path: Path):
    """@mutate / @mutate(N) is a first-class language contract enforced automatically by `strata test`."""
    good = tmp_path / "good_contract.core"
    good.write_text(
        "@mutate(100)\n"
        "fn is_adult(age: i64) -> i64 {\n"
        "  if age >= 18 {\n"
        "    return 1\n"
        "  }\n"
        "  return 0\n"
        "}\n"
        'test "kills boundary mutant" {\n'
        "  assert(is_adult(17) == 0)\n"
        "  assert(is_adult(18) == 1)\n"
        "}\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    cp_ok = _run_cli("test", str(good))
    assert cp_ok.returncode == 0, f"stdout={cp_ok.stdout}\nstderr={cp_ok.stderr}"
    assert "PASS @mutate(100) fn is_adult: 100.0% (1/1 killed)" in cp_ok.stdout

    # Weak test missing boundary 18 MUST fail `strata test` automatically!
    bad = tmp_path / "bad_contract.core"
    bad.write_text(
        "@mutate\n"
        "fn is_adult(age: i64) -> i64 {\n"
        "  if age >= 18 {\n"
        "    return 1\n"
        "  }\n"
        "  return 0\n"
        "}\n"
        'test "misses exact boundary 18" {\n'
        "  assert(is_adult(10) == 0)\n"
        "  assert(is_adult(25) == 1)\n"
        "}\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    cp_fail = _run_cli("test", str(bad))
    assert cp_fail.returncode == 1, f"Expected @mutate contract failure, got stdout={cp_fail.stdout}"
    assert "FAIL @mutate(100) fn is_adult: 0.0% (0/1 killed)" in cp_fail.stdout
    assert "CmpOp '>=' -> '>'" in cp_fail.stdout
