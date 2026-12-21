"""Tests for Milestone M3 stdlib batteries: std.arena, std.list, std.dict, std.file, and std.string extensions."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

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
    d = tmp_path_factory.mktemp("stratac_m3")
    s0 = d / "stratac0"
    s1 = d / "stratac1"
    s2 = d / "stratac2"
    r0 = _strata("build", str(REPO_ROOT / "compiler" / "stratac.core"), "-o", str(s0))
    assert r0.returncode == 0, r0.stderr
    r1 = subprocess.run([str(s0), str(REPO_ROOT / "compiler" / "stratac.core"), str(s1)], capture_output=True, text=True)
    assert r1.returncode == 0, r1.stdout + r1.stderr
    r2 = subprocess.run([str(s1), str(REPO_ROOT / "compiler" / "stratac.core"), str(s2)], capture_output=True, text=True)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    assert s1.read_bytes() == s2.read_bytes()
    return s1


def test_std_arena_list_dict_stage0_and_stage2(stratac_bin: Path, tmp_path: Path) -> None:
    src = """import std.arena
import std.list
import std.dict

a = arena.new(65536)
valid = arena.is_valid(a)
m0 = arena.mark(a)
p = arena.alloc(a, 13)
arena.wr8(p, 83)
arena.wr8(p + 1, 84)
b0 = arena.rd8(p)
b1 = arena.rd8(p + 1)
used1 = arena.used(a)
ovf = arena.alloc(a, 999999)
arena.reset_to(a, m0)
used0 = arena.used(a)

xs = list.make(a, 4)
ok1 = list.push(xs, 10)
ok2 = list.push(xs, 20)
ok3 = list.push(xs, 30)
ok4 = list.push(xs, 40)
full = list.push(xs, 50)
s = list.total(xs)
popped = list.pop(xs, -1)
idx20 = list.find(xs, 20)
has99 = list.has_val(xs, 99)

d = dict.init(a, 8)
dict.put(d, 1, 100)
dict.put(d, 9, 900)
dict.put(d, 17, 1700)
dict.put(d, 9, 909)
del1 = dict.remove(d, 9)
del_miss = dict.remove(d, 999)
dict.put(d, 25, 2500)
v1 = dict.fetch(d, 1, -1)
v9 = dict.fetch(d, 9, -1)
v17 = dict.fetch(d, 17, -1)
v25 = dict.fetch(d, 25, -1)
cnt = dict.entries(d)
dict.wipe(d)
cnt_after = dict.entries(d)
arena.reset(a)
used_reset = arena.used(a)
arena.destroy(a)
print("{valid},{b0},{b1},{used1},{ovf},{used0},{ok1},{full},{s},{popped},{idx20},{has99},{del1},{del_miss},{v1},{v9},{v17},{v25},{cnt},{cnt_after},{used_reset}")
"""
    expected = "1,83,84,16,0,0,1,0,100,40,1,0,1,0,100,-1,1700,2500,3,0,0\n"
    sp = tmp_path / "m3_ald.core"
    b0 = tmp_path / "m3_ald_s0"
    b2 = tmp_path / "m3_ald_s2"
    sp.write_text(src, encoding="utf-8")

    r0 = _strata("build", "--target", "linux-x86_64", str(sp), "-o", str(b0))
    assert r0.returncode == 0, r0.stderr
    run0 = subprocess.run([str(b0)], capture_output=True, text=True, timeout=5)
    assert run0.returncode == 0
    assert run0.stdout == expected

    r2 = subprocess.run([str(stratac_bin), str(sp), str(b2)], cwd=str(REPO_ROOT), capture_output=True, text=True)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    run2 = subprocess.run([str(b2)], capture_output=True, text=True, timeout=5)
    assert run2.returncode == 0
    assert run2.stdout == expected


def test_std_string_extensions_stage0(tmp_path: Path) -> None:
    src = """import std.string
line = "  alpha,beta,gamma  "
tl = string.trim_left(line)
tr = string.trim_right(line)
cl = string.trim(line)
eq1 = string.eq(cl, "alpha,beta,gamma")
eq2 = string.eq(cl, "alpha")
ix = string.index_of(cl, "beta")
miss = string.index_of(cl, "zzz")
cp = string.count_parts(cl, 44)
p0 = string.split_nth(cl, 44, 0)
p1 = string.split_nth(cl, 44, 1)
p2 = string.split_nth(cl, 44, 2)
p3 = string.split_nth(cl, 44, 3)
print("{tl.len},{tr.len},{eq1},{eq2},{ix},{miss},{cp},{p0}|{p1}|{p2}|{p3.len}")
"""
    expected = "18,18,1,0,6,-1,3,alpha|beta|gamma|0\n"
    sp = tmp_path / "m3_str.core"
    b0 = tmp_path / "m3_str_s0"
    sp.write_text(src, encoding="utf-8")

    r0 = _strata("build", "--target", "linux-x86_64", str(sp), "-o", str(b0))
    assert r0.returncode == 0, r0.stderr
    run0 = subprocess.run([str(b0)], capture_output=True, text=True, timeout=5)
    assert run0.returncode == 0
    assert run0.stdout == expected


def test_std_string_i64_helpers_stage2(stratac_bin: Path, tmp_path: Path) -> None:
    """Slice-returning functions (trim_left/split_nth) await Stage 2 (ptr,len) returns; i64 helpers have full parity."""
    src = """import std.string
cl = "alpha,beta,gamma"
eq1 = string.eq(cl, "alpha,beta,gamma")
eq2 = string.eq(cl, "alpha")
ix = string.index_of(cl, "beta")
miss = string.index_of(cl, "zzz")
cp = string.count_parts(cl, 44)
print("{eq1},{eq2},{ix},{miss},{cp}")
"""
    sp = tmp_path / "m3_str2.core"
    b2 = tmp_path / "m3_str2_s2"
    sp.write_text(src, encoding="utf-8")
    r2 = subprocess.run([str(stratac_bin), str(sp), str(b2)], cwd=str(REPO_ROOT), capture_output=True, text=True)
    assert r2.returncode == 0, r2.stdout + r2.stderr
    run2 = subprocess.run([str(b2)], capture_output=True, text=True, timeout=5)
    assert run2.returncode == 0
    assert run2.stdout == "1,0,6,-1,3\n"


def test_std_file_helpers_stage0(tmp_path: Path) -> None:
    target = tmp_path / "note.txt"
    exe_target = tmp_path / "run.sh"
    src = f"""import std.file
p = "{target}"
ex = "{exe_target}"
before = file.can_read(p)
w1 = file.write_text(p, "hello ")
a1 = file.append_text(p, "world")
wx1 = file.write_exec(ex, "#!/bin/sh\\n")
after = file.can_read(p)
print("{{before}},{{w1}},{{a1}},{{wx1}},{{after}}")
"""
    sp = tmp_path / "m3_file.core"
    sp.write_text(src, encoding="utf-8")
    r = _strata("run", str(sp))
    assert r.returncode == 0, r.stderr
    assert r.stdout == "0,1,1,1,1\n"
    assert target.read_text(encoding="utf-8") == "hello world"
    assert os.access(exe_target, os.X_OK)
