"""Tests for pure-STRATA stdlib modules: std.sync, std.fs, std.toml, std.json_scan, and slimmed tools."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _need_bootstrap() -> tuple[Path, Path]:
    stratac = ROOT / "build" / "stratac"
    launcher = ROOT / "build" / "strata"
    if not stratac.exists() or not launcher.exists():
        pytest.skip("bootstrap binaries not built")
    return stratac, launcher


def test_std_sync_futex_primitives_stage0_and_stage2(tmp_path: Path):
    stratac, _ = _need_bootstrap()
    src = tmp_path / "sync_test.core"
    src.write_text(
        "import std.atomic\n"
        "import std.sync\n"
        "import std.sys\n\n"
        "buf mtx[64]\nbuf shared_val[64]\n"
        "buf once_flag[64]\nbuf once_cnt[64]\nbuf once_data[64]\n"
        "buf wg[64]\nbuf wg_done_cnt[64]\n"
        "buf rwl[64]\nbuf rw_sum[64]\n"
        "buf sem[64]\nbuf sem_active[64]\nbuf sem_max[64]\n\n"
        "@no_alloc\nfn mtx_worker(id: i64) -> i64 {\n"
        "    ms = mtx[0..64]\n    svs = shared_val[0..64]\n"
        "    m = sys.slice_ptr(ms)\n    sv = sys.slice_ptr(svs)\n"
        "    i = 0\n    loop i < 2000 {\n"
        "        sync.mutex_lock(m)\n"
        "        v = atomic.load(sv)\n        atomic.store(sv, v + 1)\n"
        "        sync.mutex_unlock(m)\n        i += 1\n    }\n    return 0\n}\n\n"
        "@no_alloc\nfn once_worker(id: i64) -> i64 {\n"
        "    os = once_flag[0..64]\n    ocs = once_cnt[0..64]\n    ods = once_data[0..64]\n"
        "    o = sys.slice_ptr(os)\n    oc = sys.slice_ptr(ocs)\n    od = sys.slice_ptr(ods)\n"
        "    if sync.once_begin(o) == 1 {\n"
        "        atomic.add(oc, 1)\n        atomic.store(od, 999)\n        sync.once_done(o)\n    }\n"
        "    return atomic.load(od)\n}\n\n"
        "@no_alloc\nfn wg_worker(id: i64) -> i64 {\n"
        "    ws = wg[0..64]\n    dcs = wg_done_cnt[0..64]\n"
        "    w = sys.slice_ptr(ws)\n    dc = sys.slice_ptr(dcs)\n"
        "    i = 0\n    s = 0\n    loop i < 4000 { s += i\n i += 1 }\n"
        "    atomic.add(dc, 1)\n    sync.wg_done(w)\n    return s\n}\n\n"
        "@no_alloc\nfn rw_writer(id: i64) -> i64 {\n"
        "    rws = rwl[0..64]\n    rss = rw_sum[0..64]\n"
        "    rw = sys.slice_ptr(rws)\n    rs = sys.slice_ptr(rss)\n"
        "    i = 0\n    loop i < 500 {\n"
        "        sync.rw_write_lock(rw)\n        v = atomic.load(rs)\n        atomic.store(rs, v + 1)\n"
        "        sync.rw_write_unlock(rw)\n        i += 1\n    }\n    return 0\n}\n\n"
        "@no_alloc\nfn rw_reader(id: i64) -> i64 {\n"
        "    rws = rwl[0..64]\n    rss = rw_sum[0..64]\n"
        "    rw = sys.slice_ptr(rws)\n    rs = sys.slice_ptr(rss)\n"
        "    last = 0\n    i = 0\n    loop i < 500 {\n"
        "        sync.rw_read_lock(rw)\n        cur = atomic.load(rs)\n"
        "        if cur < last { return -1 }\n        last = cur\n"
        "        sync.rw_read_unlock(rw)\n        i += 1\n    }\n    return 0\n}\n\n"
        "@no_alloc\nfn sem_worker(id: i64) -> i64 {\n"
        "    sps = sem[0..64]\n    acs = sem_active[0..64]\n    mxs = sem_max[0..64]\n"
        "    sp = sys.slice_ptr(sps)\n    ac = sys.slice_ptr(acs)\n    mx = sys.slice_ptr(mxs)\n"
        "    i = 0\n    loop i < 400 {\n"
        "        sync.sem_acquire(sp)\n"
        "        now = atomic.add(ac, 1) + 1\n"
        "        prev_m = atomic.load(mx)\n        if now > prev_m { atomic.store(mx, now) }\n"
        "        atomic.add(ac, -1)\n        sync.sem_release(sp)\n        i += 1\n    }\n    return 0\n}\n\n"
        'test "Mutex" {\n'
        "    ms = mtx[0..64]\n    svs = shared_val[0..64]\n"
        "    m = sys.slice_ptr(ms)\n    sv = sys.slice_ptr(svs)\n"
        "    sync.mutex_init(m)\n    atomic.store(sv, 0)\n"
        "    assert(sync.mutex_try_lock(m) == 1)\n    assert(sync.mutex_try_lock(m) == 0)\n    sync.mutex_unlock(m)\n"
        "    t0 = thread_spawn(mtx_worker, 0)\n    t1 = thread_spawn(mtx_worker, 1)\n"
        "    t2 = thread_spawn(mtx_worker, 2)\n    t3 = thread_spawn(mtx_worker, 3)\n"
        "    thread_join(t0)\n    thread_join(t1)\n    thread_join(t2)\n    thread_join(t3)\n"
        "    assert(atomic.load(sv) == 8000)\n}\n\n"
        'test "Once" {\n'
        "    os = once_flag[0..64]\n    ocs = once_cnt[0..64]\n    ods = once_data[0..64]\n"
        "    o = sys.slice_ptr(os)\n    oc = sys.slice_ptr(ocs)\n    od = sys.slice_ptr(ods)\n"
        "    sync.once_init(o)\n    atomic.store(oc, 0)\n    atomic.store(od, 0)\n"
        "    t0 = thread_spawn(once_worker, 0)\n    t1 = thread_spawn(once_worker, 1)\n"
        "    t2 = thread_spawn(once_worker, 2)\n    t3 = thread_spawn(once_worker, 3)\n"
        "    assert(thread_join(t0) == 999)\n    assert(thread_join(t1) == 999)\n"
        "    assert(thread_join(t2) == 999)\n    assert(thread_join(t3) == 999)\n"
        "    assert(atomic.load(oc) == 1)\n    assert(sync.once_is_done(o) == 1)\n}\n\n"
        'test "WaitGroup" {\n'
        "    ws = wg[0..64]\n    dcs = wg_done_cnt[0..64]\n"
        "    w = sys.slice_ptr(ws)\n    dc = sys.slice_ptr(dcs)\n"
        "    sync.wg_init(w)\n    atomic.store(dc, 0)\n    sync.wg_add(w, 4)\n"
        "    t0 = thread_spawn(wg_worker, 0)\n    t1 = thread_spawn(wg_worker, 1)\n"
        "    t2 = thread_spawn(wg_worker, 2)\n    t3 = thread_spawn(wg_worker, 3)\n"
        "    sync.wg_wait(w)\n    assert(atomic.load(dc) == 4)\n"
        "    thread_join(t0)\n    thread_join(t1)\n    thread_join(t2)\n    thread_join(t3)\n}\n\n"
        'test "RwLock" {\n'
        "    rws = rwl[0..64]\n    rss = rw_sum[0..64]\n"
        "    rw = sys.slice_ptr(rws)\n    rs = sys.slice_ptr(rss)\n"
        "    sync.rw_init(rw)\n    atomic.store(rs, 0)\n"
        "    assert(sync.rw_try_read_lock(rw) == 1)\n    assert(sync.rw_try_write_lock(rw) == 0)\n    sync.rw_read_unlock(rw)\n"
        "    t0 = thread_spawn(rw_writer, 0)\n    t1 = thread_spawn(rw_writer, 1)\n"
        "    t2 = thread_spawn(rw_reader, 2)\n    t3 = thread_spawn(rw_reader, 3)\n"
        "    thread_join(t0)\n    thread_join(t1)\n    assert(thread_join(t2) == 0)\n    assert(thread_join(t3) == 0)\n"
        "    assert(atomic.load(rs) == 1000)\n}\n\n"
        'test "Semaphore" {\n'
        "    sps = sem[0..64]\n    acs = sem_active[0..64]\n    mxs = sem_max[0..64]\n"
        "    sp = sys.slice_ptr(sps)\n    ac = sys.slice_ptr(acs)\n    mx = sys.slice_ptr(mxs)\n"
        "    sync.sem_init(sp, 2)\n    atomic.store(ac, 0)\n    atomic.store(mx, 0)\n"
        "    assert(sync.sem_try_acquire(sp) == 1)\n    assert(sync.sem_try_acquire(sp) == 1)\n    assert(sync.sem_try_acquire(sp) == 0)\n"
        "    sync.sem_release(sp)\n    sync.sem_release(sp)\n"
        "    t0 = thread_spawn(sem_worker, 0)\n    t1 = thread_spawn(sem_worker, 1)\n"
        "    t2 = thread_spawn(sem_worker, 2)\n    t3 = thread_spawn(sem_worker, 3)\n"
        "    thread_join(t0)\n    thread_join(t1)\n    thread_join(t2)\n    thread_join(t3)\n"
        "    assert(atomic.load(mx) <= 2)\n    assert(atomic.load(ac) == 0)\n}\n",
        encoding="utf-8",
    )

    out2 = tmp_path / "sync_s2"
    subprocess.run([str(stratac), "--test", str(src), str(out2)], cwd=ROOT, check=True)
    r2 = subprocess.run([str(out2)], capture_output=True, text=True, check=True)
    assert r2.stdout.count("PASS ") == 5

    env0 = {"STRATA_PYTHON": "1", "PYTHONPATH": str(ROOT / "src"), "PATH": os.environ.get("PATH", "")}
    r0 = subprocess.run([str(ROOT / "strata"), "test", str(src)], cwd=ROOT, env=env0, capture_output=True, text=True, check=True)
    assert r0.stdout.count("PASS ") == 5


def test_std_fs_toml_json_scan_and_zero_rm_clean(tmp_path: Path):
    stratac, launcher = _need_bootstrap()

    # 1) clean --json removes nested dir without /bin/rm and does NOT follow symlinks
    ext = tmp_path / "external_keep"
    ext.mkdir()
    (ext / "keep.txt").write_text("safe", encoding="utf-8")
    proj = tmp_path / "proj"
    (proj / "build" / "sub" / "deep").mkdir(parents=True)
    (proj / "build" / "sub" / "deep" / "a.bin").write_bytes(b"abc")
    os.symlink(ext, proj / "build" / "link_out")
    (proj / "strata.toml").write_text('[project]\nname = "p"\nversion = "0.1.0"\nentry = "main.core"\n', encoding="utf-8")

    rc = subprocess.run([str(launcher), "clean", "--json"], cwd=proj, env={"PATH": "/nonexistent"}, capture_output=True, text=True, check=True)
    data = json.loads(rc.stdout)
    assert data["ok"] is True and data["removed"] is True
    assert not (proj / "build").exists()
    assert (ext / "keep.txt").read_text(encoding="utf-8") == "safe"

    # 2) std.fs mkdir_p/is_dir/is_reg/is_symlink/file_size/rm_rf + std.toml + std.json_scan
    src = tmp_path / "libs_test.core"
    target_dir = tmp_path / "mk" / "nested"
    tpath = str(target_dir)
    jfile = tmp_path / "sample.toml"
    jfile.write_text('  name = "strata_lib"  \n', encoding="utf-8")
    src.write_text(
        "import std.fs\n"
        "import std.json_scan\n"
        "import std.sys\n"
        "import std.toml\n\n"
        "buf tb[256]\n\n"
        'test "std.fs mkdir_p and metadata" {\n'
        f'    p = "{tpath}"\n'
        "    pp = sys.slice_ptr(p)\n"
        "    assert(fs.mkdir_p(pp, 493) == 0)\n"
        "    assert(fs.is_dir(pp) == 1)\n"
        "    assert(fs.is_reg(pp) == 0)\n"
        "    assert(fs.rm_rf(pp) == 0)\n"
        "    assert(fs.exists(pp) == 0)\n"
        "}\n\n"
        'test "std.toml helpers" {\n'
        f'    tp = "{jfile}"\n'
        "    bsl = tb[0..256]\n"
        "    bp = sys.slice_ptr(bsl)\n"
        "    n = toml.read_file_ptr(sys.slice_ptr(tp), bp, 256)\n"
        "    assert(n > 0)\n"
        "    a = toml.trim_left(bp, 0, n)\n"
        "    b = toml.trim_right(bp, a, n - 1)\n"
        '    q = toml.find_quoted_val(bp, a, b, "name")\n'
        "    assert(q >= 0)\n"
        "    assert(toml.quoted_end(bp, q, b) - q == 10)\n"
        "}\n\n"
        'test "std.json_scan helpers" {\n'
        '    j = "{\\"count\\": 42, \\"ok\\": true, \\"tag\\": \\"abc\\"}"\n'
        "    jp = sys.slice_ptr(j)\n"
        '    assert(json_scan.extract_int(jp, j.len, "count", 0) == 42)\n'
        '    assert(json_scan.extract_bool(jp, j.len, "ok", 0) == 1)\n'
        '    vs = json_scan.str_val_start(jp, j.len, "tag", 0)\n'
        "    assert(vs >= 0)\n"
        "    assert(json_scan.str_val_end(jp, j.len, vs) - vs == 3)\n"
        "}\n",
        encoding="utf-8",
    )

    out2 = tmp_path / "libs_s2"
    subprocess.run([str(stratac), "--test", str(src), str(out2)], cwd=ROOT, check=True)
    r2 = subprocess.run([str(out2)], capture_output=True, text=True, check=True)
    assert r2.stdout.count("PASS ") == 3
