"""Tests for Milestone M2 ergonomics: {expr} interpolation in print, if-expressions, and implicit exit(0)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from strata.interp.core2_interp import exec_core2
from strata.ir.span import ParseError, TypeCheckError
from strata.pipeline import compile_all_layers

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}


def _strata(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=str(REPO_ROOT),
        env=ENV,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="module")
def stratac_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("stratac_m2")
    s0 = d / "stratac0"
    s1 = d / "stratac1"
    s2 = d / "stratac2"
    r0 = _strata("build", str(REPO_ROOT / "compiler" / "stratac.core"), "-o", str(s0))
    assert r0.returncode == 0, r0.stderr
    r1 = subprocess.run([str(s0), str(REPO_ROOT / "compiler" / "stratac.core"), str(s1)], capture_output=True, text=True)
    assert r1.returncode == 0, r1.stdout + r1.stderr
    r2 = subprocess.run([str(s1), str(REPO_ROOT / "compiler" / "stratac.core"), str(s2)], capture_output=True, text=True)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    assert s1.read_bytes() == s2.read_bytes(), "Stage 2 != Stage 3 fixed point mismatch"
    return s1


def test_print_expr_interpolation_stage0_and_stage2_parity(stratac_bin: Path, tmp_path: Path) -> None:
    src = """const BASE = 10
fn dbl(v: i64) -> i64 {
    return v * 2
}
a = 7
b = 3
print("sum={a + b}, mod={a % b}, fn={dbl(a)}, c={BASE * 2 + 1}, max={if a > b { a } else { b }}")
print("{\\"ok\\": true, \\"n\\": {a + b}}")
print("{unknown_literal}")
"""
    expected = 'sum=10, mod=1, fn=14, c=21, max=7\n{"ok": true, "n": 10}\n{unknown_literal}\n'

    core2 = compile_all_layers(src)["core2"]
    rc, stdout = exec_core2(core2)
    assert rc == 0
    assert stdout == expected

    sp = tmp_path / "interp.core"
    b0 = tmp_path / "interp_s0"
    b2 = tmp_path / "interp_s2"
    sp.write_text(src, encoding="utf-8")

    r0 = _strata("build", "--target", "linux-x86_64", str(sp), "-o", str(b0))
    assert r0.returncode == 0, r0.stderr
    run0 = subprocess.run([str(b0)], capture_output=True, text=True, timeout=5)
    assert run0.returncode == 0
    assert run0.stdout == expected

    r2 = subprocess.run([str(stratac_bin), str(sp), str(b2)], capture_output=True, text=True)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    run2 = subprocess.run([str(b2)], capture_output=True, text=True, timeout=5)
    assert run2.returncode == 0
    assert run2.stdout == expected


def test_if_expr_short_circuit_chained_and_nested(stratac_bin: Path, tmp_path: Path) -> None:
    src = """fn classify(x: i64) -> i64 {
    return if x > 0 { 1 } else if x < 0 { -1 } else { 0 }
}
a = 10
b = 25
m = if a > b { a } else { b }
d = 0
safe = if d != 0 { 100 / d } else { 77 }
nested = if a > 0 { if b > 20 { 42 } else { 1 } } else { 2 }
arith = 5 + if a < b { 3 } else { 9 } * 2
c1 = classify(9)
c2 = classify(-4)
c3 = classify(0)
print("{m},{safe},{nested},{arith},{c1},{c2},{c3}")
"""
    expected = "25,77,42,11,1,-1,0\n"

    core2 = compile_all_layers(src)["core2"]
    rc, stdout = exec_core2(core2)
    assert rc == 0
    assert stdout == expected

    sp = tmp_path / "ifexpr.core"
    b0 = tmp_path / "ifexpr_s0"
    b2 = tmp_path / "ifexpr_s2"
    sp.write_text(src, encoding="utf-8")

    r0 = _strata("build", "--target", "linux-x86_64", str(sp), "-o", str(b0))
    assert r0.returncode == 0, r0.stderr
    run0 = subprocess.run([str(b0)], capture_output=True, text=True, timeout=5)
    assert run0.returncode == 0
    assert run0.stdout == expected

    r2 = subprocess.run([str(stratac_bin), str(sp), str(b2)], capture_output=True, text=True)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    run2 = subprocess.run([str(b2)], capture_output=True, text=True, timeout=5)
    assert run2.returncode == 0
    assert run2.stdout == expected


def test_if_expr_errors_and_float_support() -> None:
    src = """fn pick(ok: i64) -> f64 {
    return if ok == 1 { 1.5 } else { 2.5 }
}
r1: f64 = pick(1)
print(r1)
"""
    core2 = compile_all_layers(src)["core2"]
    assert any(st["node"] == "IfStmt" for st in core2["functions"][0]["body"])

    with pytest.raises(ParseError):
        compile_all_layers("x = if 1 == 1 { 2 }\n")
    with pytest.raises(TypeCheckError, match="compatible types"):
        compile_all_layers('x = if 1 == 1 { 2 } else { "bad" }\n')
    with pytest.raises(TypeCheckError, match="scalar types"):
        compile_all_layers('msg = if 1 == 1 { "yes" } else { "no" }\n')


def test_strata_run_implicit_exit_zero(tmp_path: Path) -> None:
    sp = tmp_path / "hello.core"
    sp.write_text('n = 6 * 7\nprint("answer={n}")\n', encoding="utf-8")
    r = _strata("run", str(sp))
    assert r.returncode == 0, r.stderr
    assert r.stdout == "answer=42\n"
