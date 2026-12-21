"""Tests for Milestone M1/M2: modulo '%' (Stage 0 + Stage 2), @target, pub fn, and extern skip."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from strata.interp.core2_interp import exec_core2
from strata.ir.span import LayerBoundaryError, TypeCheckError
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
    d = tmp_path_factory.mktemp("stratac_m1")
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


def test_modulo_stage0_interp_and_native_match_c_trunc_semantics(tmp_path: Path) -> None:
    src = """const C = 17 % 5
fn rem(a: i64, b: i64) -> i64 {
    return a % b
}
a = 10 % 3
b = -7 % 3
c = 7 % -3
d = -7 % -3
e = 10 + 7 % 4 * 2
f = (100 % 30) % (7 % 5)
g = rem(29, 6)
print("{C},{a},{b},{c},{d},{e},{f},{g}")
exit(0)
"""
    core2 = compile_all_layers(src)["core2"]
    rc, stdout = exec_core2(core2)
    assert rc == 0
    assert stdout == "2,1,-1,1,-1,16,0,5\n"

    sp = tmp_path / "mod.core"
    bp = tmp_path / "mod_s0"
    sp.write_text(src, encoding="utf-8")
    r_b = _strata("build", "--target", "linux-x86_64", str(sp), "-o", str(bp))
    assert r_b.returncode == 0, r_b.stderr
    r_run = subprocess.run([str(bp)], capture_output=True, text=True, timeout=5)
    assert r_run.returncode == 0
    assert r_run.stdout == "2,1,-1,1,-1,16,0,5\n"


def test_modulo_const_by_zero_and_f64_rejected() -> None:
    with pytest.raises(TypeCheckError, match="Modulo by zero"):
        compile_all_layers("const BAD = 10 % 0\nexit(0)\n")
    with pytest.raises(LayerBoundaryError, match="integer types"):
        compile_all_layers("a: f64 = 5.0\nb: f64 = 2.0\nc: f64 = a % b\nexit(0)\n")


def test_modulo_stage2_matches_stage0(stratac_bin: Path, tmp_path: Path) -> None:
    src = """const C = 17 % 5
fn rem(a: i64, b: i64) -> i64 {
    return a % b
}
a = 10 % 3
b = -7 % 3
c = 7 % -3
d = -7 % -3
e = 10 + 7 % 4 * 2
f = (100 % 30) % (7 % 5)
g = rem(29, 6)
print("{C},{a},{b},{c},{d},{e},{f},{g}")
exit(0)
"""
    sp = tmp_path / "mod2.core"
    bp = tmp_path / "mod2_s2"
    sp.write_text(src, encoding="utf-8")
    c = subprocess.run([str(stratac_bin), str(sp), str(bp)], capture_output=True, text=True)
    assert c.returncode == 0, c.stdout + c.stderr
    r = subprocess.run([str(bp)], capture_output=True, text=True, timeout=5)
    assert r.returncode == 0
    assert r.stdout == "2,1,-1,1,-1,16,0,5\n"


def test_stage2_target_conditional_and_pub_fn(stratac_bin: Path, tmp_path: Path) -> None:
    src = """@target(linux)
pub fn plat_id() -> i64 {
    return 11
}

@target(windows)
extern "KERNEL32.dll" fn FakeWinApi() -> i64

@target(windows)
pub fn plat_id() -> i64 {
    return 22
}

print(plat_id())
exit(0)
"""
    sp = tmp_path / "tgt.core"
    bl = tmp_path / "tgt_lin"
    bw = tmp_path / "tgt_win.exe"
    sp.write_text(src, encoding="utf-8")

    cl = subprocess.run([str(stratac_bin), "--target", "linux-x86_64", str(sp), str(bl)], capture_output=True, text=True)
    assert cl.returncode == 0, cl.stdout + cl.stderr
    rl = subprocess.run([str(bl)], capture_output=True, text=True, timeout=5)
    assert rl.returncode == 0
    assert rl.stdout == "11\n"

    cw = subprocess.run([str(stratac_bin), "--target", "windows-x86_64", str(sp), str(bw)], capture_output=True, text=True)
    assert cw.returncode == 0, cw.stdout + cw.stderr
    assert bw.read_bytes()[:2] == b"MZ"


def test_stage2_std_os_and_process_respect_linux_target(stratac_bin: Path, tmp_path: Path) -> None:
    src = """import std.os
import std.process
p1 = os.getpid()
p2 = process.pid()
if p1 > 0 and p1 == p2 {
    print("PID_OK")
} else {
    print("PID_BAD")
}
exit(0)
"""
    sp = tmp_path / "pids.core"
    bp = tmp_path / "pids"
    sp.write_text(src, encoding="utf-8")
    c = subprocess.run([str(stratac_bin), str(sp), str(bp)], cwd=str(REPO_ROOT), capture_output=True, text=True)
    assert c.returncode == 0, c.stdout + c.stderr
    r = subprocess.run([str(bp)], capture_output=True, text=True, timeout=5)
    assert r.returncode == 0
    assert r.stdout == "PID_OK\n"
