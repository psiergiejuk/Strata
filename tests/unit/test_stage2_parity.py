"""Regression tests for Stage 2 pure-STRATA compiler (stratac) runtime parity."""

from __future__ import annotations

import os
import shutil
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


def _compile_and_run(
    stratac: Path, tmp_path: Path, name: str, source: str, *, test_mode: bool = False
) -> subprocess.CompletedProcess[str]:
    src = tmp_path / f"{name}.core"
    out = tmp_path / f"{name}{'_t' if test_mode else ''}"
    src.write_text(source, encoding="utf-8")
    cmd = [str(stratac)]
    if test_mode:
        cmd.append("--test")
    cmd.extend([str(src), str(out)])
    c = subprocess.run(cmd, cwd=str(tmp_path), capture_output=True, text=True)
    assert c.returncode == 0, c.stdout + c.stderr
    return subprocess.run([str(out)], cwd=str(tmp_path), capture_output=True, text=True, timeout=5)


@pytest.fixture(scope="module")
def stratac_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("stratac_parity")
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


def test_match_result_ok_err_and_nested(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "match_res",
        """fn make_res(x: i64) -> Result<i64, i64> {
    if x < 0 { return Err(77) }
    return Ok(x)
}
a = -1
match make_res(24) {
    Ok(v) { a = v }
    Err(e) { a = -1 }
}
b = -1
match make_res(-3) {
    Ok(v) { b = 0 }
    Err(e) { b = e }
}
c = -1
match make_res(42) {
    Err(e) { c = -1 }
    Ok(v) { c = v }
}
d = 0
match make_res(5) {
    Ok(x) {
        match make_res(-1) {
            Ok(y) { d = 0 }
            Err(e) { d = x + e }
        }
    }
    Err(e) { d = -1 }
}
print("{a},{b},{c},{d}")
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == "24,77,42,82\n"


def test_match_result_inside_loop_does_not_corrupt_enclosing_block(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "match_loop",
        """fn maybe_val(i: i64) -> Option<i64> {
    if i == 3 { return None }
    return Some(i * 10)
}
total = 0
misses = 0
i = 0
loop i < 5 {
    match maybe_val(i) {
        Some(v) { total = total + v }
        None { misses = misses + 1 }
    }
    i = i + 1
}
print("{total},{misses}")
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == "70,1\n"


def test_match_result_inside_test_executes_following_assert(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "match_test_fail",
        """fn ok() -> Result<i64, i64> { return Ok(24) }
test "assert after match must actually run" {
    x = -1
    match ok() {
        Ok(v) { x = v }
        Err(e) { x = -1 }
    }
    assert(x == 999)
}
exit(0)
""",
        test_mode=True,
    )
    assert res.returncode == 1
    assert "FAIL assert after match must actually run" in res.stdout


def test_option_constructors_and_predicates(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "option_ops",
        """fn s() -> Option<i64> { return Some(10) }
fn n() -> Option<i64> { return None }
print(is_some(s()))
print(is_none(s()))
print(is_some(n()))
print(is_none(n()))
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == "1\n0\n0\n1\n"


def test_table_min_max_including_negative_values(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "tbl_minmax",
        """table t[4] { v: i64 }
t.v[0] = -50
t.v[1] = 113
t.v[2] = -200
t.v[3] = 90
print(t.min(v))
print(t.max(v))
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == "-200\n113\n"


def test_standalone_try_and_defer_preserve_result_pair(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "try_defer",
        """buf log[8]
fn mark(v: i64) -> i64 {
    log[0] = log[0] + v
    return 0
}
fn step(x: i64) -> Result<i64, i64> {
    if x < 0 { return Err(9) }
    return Ok(x)
}
fn caller(x: i64) -> Result<i64, i64> {
    defer mark(1)
    step(x)?
    return Ok(12)
}
a = -1
match caller(5) {
    Ok(v) { a = v }
    Err(e) { a = e }
}
b = -1
match caller(-1) {
    Ok(v) { b = v }
    Err(e) { b = e }
}
m = log[0]
print("{a},{b},{m}")
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == "12,9,2\n"


def test_file_open_literal_and_slice_and_cr_escape(stratac_bin: Path, tmp_path: Path) -> None:
    data = tmp_path / "sample.txt"
    data.write_bytes(b"a\r\nb")
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "fo_cr",
        """buf out[16]
buf pbuf[32]
s = "a\\r\\nb"
print(s.len)
print(s[1])
fd1 = file_open("sample.txt", "r")
n1 = file_read(fd1, out, 16)
file_close(fd1)
p = "sample.txt"
for i in 0..p.len { pbuf[i] = p[i] }
pbuf[p.len] = 0
psl = pbuf[0..p.len + 1]
fd2 = file_open(psl, "r")
n2 = file_read(fd2, out, 16)
file_close(fd2)
print("{n1},{n2}")
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == "4\n13\n4,4\n"


@pytest.mark.parametrize(
    "rel_dir",
    [
        "suite/applications/csv_analytics",
        "suite/applications/log_analyzer",
        "suite/applications/mini_kv_db",
        "suite/concurrency/ipc_pipeline",
        "suite/concurrency/thread_pool",
        "suite/gui/notes_app",
        "suite/performance/hash_table",
        "suite/performance/matmul",
        "suite/performance/memory_bw",
        "suite/performance/soa_vs_aos",
        "suite/performance/sorting",
        "suite/platform/universal_cli",
        "suite/quality/contract_fortress",
        "suite/quality/json_fuzz",
        "suite/toolchain/agent_challenge",
    ],
)
def test_suite_runtime_parity_stage0_vs_stage2(stratac_bin: Path, tmp_path: Path, rel_dir: str) -> None:
    pdir = REPO_ROOT / rel_dir
    src = pdir / "main.core"
    tag = rel_dir.replace("/", "__")
    b0 = tmp_path / f"{tag}_s0"
    b2 = tmp_path / f"{tag}_s2"
    t2 = tmp_path / f"{tag}_t2"

    c0 = _strata("build", "--target", "linux-x86_64", str(src), "-o", str(b0))
    assert c0.returncode == 0, c0.stderr
    c2 = subprocess.run([str(stratac_bin), str(src), str(b2)], cwd=str(pdir), capture_output=True, text=True)
    assert c2.returncode == 0, c2.stdout + c2.stderr
    c2t = subprocess.run([str(stratac_bin), "--test", str(src), str(t2)], cwd=str(pdir), capture_output=True, text=True)
    assert c2t.returncode == 0, c2t.stdout + c2t.stderr

    d0 = tmp_path / f"{tag}_d0"
    d2 = tmp_path / f"{tag}_d2"
    dt2 = tmp_path / f"{tag}_dt2"
    d0.mkdir()
    d2.mkdir()
    dt2.mkdir()
    for item in pdir.iterdir():
        if item.is_file():
            shutil.copy2(item, d0 / item.name)
            shutil.copy2(item, d2 / item.name)
            shutil.copy2(item, dt2 / item.name)

    r0 = subprocess.run([str(b0)], cwd=str(d0), capture_output=True, text=True, timeout=5)
    r2 = subprocess.run([str(b2)], cwd=str(d2), capture_output=True, text=True, timeout=5)
    rt2 = subprocess.run([str(t2)], cwd=str(dt2), capture_output=True, text=True, timeout=5)
    assert r0.returncode == r2.returncode
    assert r0.stdout == r2.stdout
    assert rt2.returncode == 0, rt2.stdout + rt2.stderr


def test_transitive_with_mock_isolation(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "transitive_mock",
        """fn real_base() -> i64 { return 100 }
fn fake_base() -> i64 { return 7 }
fn layer1(x: i64) -> i64 { return x + real_base() }
fn layer2(x: i64) -> i64 { return layer1(x) * 2 }
before = layer2(3)
inside = 0
with mock real_base = fake_base {
    inside = layer2(3)
}
after = layer2(3)
print("{before},{inside},{after}")
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == "206,20,206\n"


def test_print_brace_vs_ident_interpolation(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "brace_interp",
        """fn helper() -> i64 { return 592 }
tmp = helper()
id = 42
print("{")
print("  {\\"id\\": {id}, \\"empty\\": {}, \\"num\\": {1}}")
print("}")
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == '{\n  {"id": 42, "empty": {}, "num": {1}}\n}\n'


def test_standalone_thread_join_waits_for_worker(stratac_bin: Path, tmp_path: Path) -> None:
    res = _compile_and_run(
        stratac_bin,
        tmp_path,
        "standalone_join",
        """buf slot[8]
fn compute(v: i64) -> i64 {
    acc = 0
    i = 0
    loop i < 200000 {
        acc = acc + 1
        i = i + 1
    }
    slot[0] = v
    return acc
}
t = thread_spawn(compute, 99)
thread_join(t)
print(slot[0])
exit(0)
""",
    )
    assert res.returncode == 0
    assert res.stdout == "99\n"


def test_import_resolves_from_unrelated_cwd(stratac_bin: Path, tmp_path: Path) -> None:
    src = REPO_ROOT / "suite" / "concurrency" / "ipc_pipeline" / "main.core"
    out = tmp_path / "ipc_from_tmp"
    c = subprocess.run([str(stratac_bin), str(src), str(out)], cwd=str(tmp_path), capture_output=True, text=True)
    assert c.returncode == 0, c.stdout + c.stderr
    r = subprocess.run([str(out)], cwd=str(tmp_path), capture_output=True, text=True, timeout=5)
    assert r.returncode == 0
    assert r.stdout == "STRATA_IPC_PIPELINE processes=2 items=2000 sum=6005000\n"
