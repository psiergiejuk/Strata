from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.interp.core2_interp import exec_core2
from strata.ir.span import ContractError, TypeCheckError
from strata.pipeline import compile_all_layers

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_native_test_blocks_and_transitive_mocking(run_elf):
    src = (
        "fn get_hour() -> i64 {\n"
        "  return 22\n"
        "}\n"
        "fn is_work_hour() -> i64 {\n"
        "  h = get_hour()\n"
        "  if h >= 9 and h < 17 {\n"
        "    return 1\n"
        "  }\n"
        "  return 0\n"
        "}\n"
        "fn fake_noon() -> i64 {\n"
        "  return 12\n"
        "}\n"
        "fn fake_midnight() -> i64 {\n"
        "  return 0\n"
        "}\n"
        'test "real hour is after work" {\n'
        "  assert(is_work_hour() == 0)\n"
        "}\n"
        'test "mocked noon is work hour" {\n'
        "  with mock get_hour = fake_noon {\n"
        "    assert(is_work_hour() == 1)\n"
        "  }\n"
        "}\n"
        'test "mock isolation between tests" {\n'
        "  assert(is_work_hour() == 0)\n"
        "  with mock get_hour = fake_midnight {\n"
        "    assert(is_work_hour() == 0)\n"
        "  }\n"
        "}\n"
        "exit(is_work_hour())\n"
    )
    # 1) Production build strips tests completely (zero overhead)
    prod_layers = compile_all_layers(src, filename="clock.core", test_mode=False)
    prod_proc = run_elf(emit_from_core0(prod_layers["core0"]), name="clock_prod")
    assert prod_proc.returncode == 0
    assert prod_proc.stdout.decode() == ""

    # 2) Test mode runs all native test blocks with isolated static DI
    test_layers = compile_all_layers(src, filename="clock.core", test_mode=True)
    interp_rc, interp_out = exec_core2(test_layers["core2"])
    test_proc = run_elf(emit_from_core0(test_layers["core0"]), name="clock_test")
    assert test_proc.returncode == interp_rc == 0
    out = test_proc.stdout.decode()
    assert out == interp_out
    assert "PASS real hour is after work" in out
    assert "PASS mocked noon is work hour" in out
    assert "PASS mock isolation between tests" in out


def test_failing_assert_reports_failure_and_nonzero_exit(run_elf):
    src = (
        'test "passing test" {\n'
        "  assert(2 + 2 == 4)\n"
        "}\n"
        'test "failing test" {\n'
        "  assert(2 + 2 == 5)\n"
        "}\n"
    )
    layers = compile_all_layers(src, filename="fail_demo.core", test_mode=True)
    proc = run_elf(emit_from_core0(layers["core0"]), name="fail_demo")
    assert proc.returncode == 1
    out = proc.stdout.decode()
    assert "PASS passing test" in out
    assert "FAIL failing test" in out


def test_mock_outside_test_block_is_forbidden():
    src = (
        "fn real_fn() -> i64 { return 1 }\n"
        "fn fake_fn() -> i64 { return 2 }\n"
        "with mock real_fn = fake_fn {\n"
        "  exit(real_fn())\n"
        "}\n"
    )
    with pytest.raises(ContractError, match="only allowed inside"):
        compile_all_layers(src, filename="bad_mock.core", test_mode=False)


def test_mock_signature_mismatch_is_rejected():
    src = (
        "fn real_fn(a: i64) -> i64 { return a }\n"
        "fn bad_fake(a: i64, b: i64) -> i64 { return a + b }\n"
        'test "bad mock" {\n'
        "  with mock real_fn = bad_fake {\n"
        "    assert(real_fn(1) == 1)\n"
        "  }\n"
        "}\n"
    )
    with pytest.raises(TypeCheckError, match="signature mismatch"):
        compile_all_layers(src, filename="bad_sig.core", test_mode=True)


def test_production_build_still_typechecks_test_blocks():
    src = (
        "fn real_fn(a: i64) -> i64 { return a }\n"
        'test "stale test" {\n'
        "  assert(real_fn(1, 2) == 3)\n"
        "}\n"
        "exit(0)\n"
    )
    with pytest.raises(TypeCheckError):
        compile_all_layers(src, filename="stale.core", test_mode=False)


def test_strata_cli_test_subcommand(tmp_path: Path):
    sample = tmp_path / "cli_unit.core"
    sample.write_text(
        "fn double(x: i64) -> i64 { return x * 2 }\n"
        'test "double works" {\n'
        "  assert(double(21) == 42)\n"
        "}\n",
        encoding="utf-8",
    )
    res = subprocess.run(
        [str(REPO_ROOT / "strata"), "test", str(sample)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "PASS double works" in res.stdout


def test_mock_imported_std_module_and_reachable_only_specialization(run_elf):
    src = (
        "import std.math\n"
        "fn unused_helper(x: i64) -> i64 { return x + 999 }\n"
        "fn calc(x: i64) -> i64 { return math.abs(x) + 1 }\n"
        "fn fake_abs(x: i64) -> i64 { return 100 }\n"
        'test "mock imported std.math.abs" {\n'
        "  with mock math.abs = fake_abs {\n"
        "    assert(calc(-5) == 101)\n"
        "  }\n"
        "}\n"
    )
    layers = compile_all_layers(src, filename="mock_mod.core", test_mode=True)
    # Reachable-only specialization: unused_helper must NOT be cloned
    fn_names = {f["name"] for f in layers["core3"].get("functions", [])}
    assert "calc__mock_1" in fn_names
    assert "unused_helper__mock_1" not in fn_names

    proc = run_elf(emit_from_core0(layers["core0"]), name="mock_mod")
    assert proc.returncode == 0
    assert "PASS mock imported std.math.abs" in proc.stdout.decode()
