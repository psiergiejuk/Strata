"""Tests for Patch 10: guard/when syntax (Stage 0 + Stage 2), std.log flight recorder,
std.codec (endian/hex/base64/utf8), std.io (BufReader/BufWriter), std.sync Barrier/Condvar, and std.channel."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _run_both(tmp_path: Path, name: str, code: str, expected_passes: int) -> None:
    stratac = ROOT / "build" / "stratac"
    if not stratac.exists():
        pytest.skip("bootstrap binaries not built")
    src = tmp_path / f"{name}.core"
    src.write_text(code, encoding="utf-8")

    # Stage 2 native
    out2 = tmp_path / f"{name}_s2"
    subprocess.run([str(stratac), "--test", str(src), str(out2)], cwd=ROOT, check=True)
    r2 = subprocess.run([str(out2)], capture_output=True, text=True, check=True)
    assert r2.stdout.count("PASS ") == expected_passes, r2.stdout + r2.stderr

    # Stage 0 Python
    env0 = {"STRATA_PYTHON": "1", "PYTHONPATH": str(ROOT / "src"), "PATH": os.environ.get("PATH", "")}
    r0 = subprocess.run([str(ROOT / "strata"), "test", str(src)], cwd=ROOT, env=env0, capture_output=True, text=True, check=True)
    assert r0.stdout.count("PASS ") == expected_passes, r0.stdout + r0.stderr


def test_guard_and_when_syntax_stage0_and_stage2(tmp_path: Path):
    code = (
        "fn classify(t: i64) -> i64 {\n"
        "    guard t >= -50 else { return -1 }\n"
        "    guard t <= 200 else { return -2 }\n"
        "    s = when {\n"
        "        t > 80 => 3\n"
        "        t > 50 => 2\n"
        "        t > 20 => 1\n"
        "        else => 0\n"
        "    }\n"
        "    return s\n"
        "}\n\n"
        "fn compact_when(x: i64) -> i64 = when { x < 0 => -x, x == 0 => 100, else => x * 2 }\n\n"
        "fn guard_compound(a: i64, b: i64) -> i64 {\n"
        "    guard a > 0 and b > 0 else { return -1 }\n"
        "    guard a == 10 or b == 10 else { return -2 }\n"
        "    return a + b\n"
        "}\n\n"
        'test "guard and when semantics" {\n'
        "    assert(classify(-100) == -1)\n"
        "    assert(classify(250) == -2)\n"
        "    assert(classify(90) == 3)\n"
        "    assert(classify(60) == 2)\n"
        "    assert(classify(30) == 1)\n"
        "    assert(classify(5) == 0)\n"
        "    assert(compact_when(-7) == 7)\n"
        "    assert(compact_when(0) == 100)\n"
        "    assert(compact_when(9) == 18)\n"
        "    assert(guard_compound(-1, 10) == -1)\n"
        "    assert(guard_compound(10, 0) == -1)\n"
        "    assert(guard_compound(3, 4) == -2)\n"
        "    assert(guard_compound(10, 4) == 14)\n"
        "    assert(guard_compound(4, 10) == 14)\n"
        "}\n"
    )
    _run_both(tmp_path, "guard_when", code, 1)

    # Missing else => error in both Stage 0 and Stage 2
    bad = tmp_path / "bad_when.core"
    bad.write_text("x = when { 1 == 1 => 5 }\n", encoding="utf-8")
    env0 = {"STRATA_PYTHON": "1", "PYTHONPATH": str(ROOT / "src"), "PATH": os.environ.get("PATH", "")}
    r0 = subprocess.run([str(ROOT / "strata"), "check", str(bad)], cwd=ROOT, env=env0, capture_output=True, text=True)
    assert r0.returncode != 0
    r2 = subprocess.run([str(ROOT / "build" / "stratac"), str(bad), str(tmp_path / "bw")], cwd=ROOT, capture_output=True, text=True)
    assert r2.returncode != 0


def test_std_log_flight_recorder_and_json_dump(tmp_path: Path):
    stratac = ROOT / "build" / "stratac"
    if not stratac.exists():
        pytest.skip("bootstrap binaries not built")
    src = tmp_path / "log_demo.core"
    src.write_text(
        "import std.log\n"
        "log.test_begin()\n"
        'log.debug("boot")\n'
        'log.info_i64("threshold", 500)\n'
        'log.warn("high temp")\n'
        "log.test_end(1)\n"  # PASS: silent!
        "assert_cnt = log.count()\n"
        "log.test_begin()\n"
        'log.info("step \\"1\\"\\tline")\n'
        'log.error_i64("got", 522)\n'
        "log.test_end(0)\n"  # FAIL: auto-dump JSONL by default to stderr!
        "log.set_format(1)\n"
        "log.test_begin()\n"
        'log.error_i64("txt_val", -42)\n'
        "log.test_end(0)\n"
        "# Wrap-around ring buffer test (135 events -> count=128, dropped=7)\n"
        "log.set_format(0)\n"
        "log.test_begin()\n"
        "i = 0\n"
        'loop i < 135 { log.info_i64("ev", i)\n i += 1 }\n'
        "print(assert_cnt)\n"
        "print(log.count())\n"
        "print(log.dropped())\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    out2 = tmp_path / "log_s2"
    subprocess.run([str(stratac), str(src), str(out2)], cwd=ROOT, check=True)
    r2 = subprocess.run([str(out2)], capture_output=True, text=True, check=True)
    assert r2.stdout.splitlines() == ["0", "128", "7"]
    assert "boot" not in r2.stderr  # silent on PASS
    assert "--- captured log (2 events) ---" in r2.stderr
    json_lines = [ln for ln in r2.stderr.splitlines() if ln.startswith("{")]
    assert len(json_lines) == 2
    obj0 = json.loads(json_lines[0])
    obj1 = json.loads(json_lines[1])
    assert obj0["level"] == "info" and obj0["msg"] == 'step "1"\tline' and "val" not in obj0
    assert obj1["level"] == "error" and obj1["msg"] == "got" and obj1["val"] == 522
    assert "[ERROR] txt_val=-42" in r2.stderr

    # Also verify Stage 0 produces identical output & default JSONL diagnostics
    env0 = {"STRATA_PYTHON": "1", "PYTHONPATH": str(ROOT / "src"), "PATH": os.environ.get("PATH", "")}
    r0 = subprocess.run([str(ROOT / "strata"), "run", str(src)], cwd=ROOT, env=env0, capture_output=True, text=True, check=True)
    assert r0.stdout.splitlines() == ["0", "128", "7"]
    assert "boot" not in r0.stderr and "--- captured log (2 events) ---" in r0.stderr
    j0 = [ln for ln in r0.stderr.splitlines() if ln.startswith("{")]
    assert len(j0) == 2 and json.loads(j0[1])["val"] == 522
    assert "[ERROR] txt_val=-42" in r0.stderr


def test_std_log_v2_build_flags_ring_tail_file_unix_and_noop(tmp_path: Path):
    import socket

    strata_bin = ROOT / "build" / "strata"
    if not strata_bin.exists():
        pytest.skip("bootstrap binaries not built")

    # 1. features lists `log` command
    feat = json.loads(subprocess.check_output([str(strata_bin), "features"], cwd=ROOT, text=True))
    assert "log" in feat["commands"]

    # 2. Shared mmap *.ring + split thresholds (--log-level=debug --log-cmd=error) + strata log tail
    ring_path = tmp_path / "app.ring"
    app_src = tmp_path / "app_ring.core"
    app_src.write_text(
        "import std.log\n"
        'log.debug("debug_only_msg_longer_than_16_bytes")\n'
        'log.info_i64("info_n", 11)\n'
        'log.warn("odd_len_w")\n'
        'log.error_i64("err_boom", -99)\n'
        "exit(0)\n",
        encoding="utf-8",
    )
    app_bin = tmp_path / "app_ring"
    env_clean = {"PATH": "/nonexistent"}
    subprocess.run(
        [
            str(strata_bin),
            "build",
            str(app_src),
            "-o",
            str(app_bin),
            f"--log-path={ring_path}",
            "--log-level=debug",
            "--log-cmd=error",
            "--log-size=32k",
        ],
        cwd=ROOT,
        env=env_clean,
        check=True,
    )
    rr = subprocess.run([str(app_bin)], capture_output=True, text=True, check=True)
    # CMD stderr gets ONLY error (JSONL)
    err_lines = [ln for ln in rr.stderr.splitlines() if ln.strip()]
    assert len(err_lines) == 1
    assert json.loads(err_lines[0])["msg"] == "err_boom"
    assert json.loads(err_lines[0])["val"] == -99

    # strata log tail --once dumps all 4 events in JSONL
    tl = subprocess.run(
        [str(strata_bin), "log", "tail", "--once", str(ring_path)],
        cwd=ROOT,
        env=env_clean,
        capture_output=True,
        text=True,
        check=True,
    )
    evs = [json.loads(ln) for ln in tl.stdout.splitlines() if ln.strip()]
    assert [e["level"] for e in evs] == ["debug", "info", "warn", "error"]
    assert evs[0]["msg"] == "debug_only_msg_longer_than_16_bytes"
    assert evs[1]["val"] == 11 and evs[2]["msg"] == "odd_len_w" and evs[3]["val"] == -99

    # --text --last=2 returns only warn + error in text format
    tl2 = subprocess.run(
        [str(strata_bin), "log", "tail", "--text", "--last=2", "--once", str(ring_path)],
        cwd=ROOT,
        env=env_clean,
        capture_output=True,
        text=True,
        check=True,
    )
    assert tl2.stdout.splitlines() == ["[WARN]  odd_len_w", "[ERROR] err_boom=-99"]

    # 3. Ring wrap-around persistence (300 writes into 16k = 128 slots)
    wrap_ring = tmp_path / "wrap.ring"
    wrap_src = tmp_path / "wrap.core"
    wrap_src.write_text(
        "import std.log\n"
        "i = 0\n"
        'loop i < 300 { log.info_i64("seq", i)\n i += 1 }\n'
        "exit(0)\n",
        encoding="utf-8",
    )
    wrap_bin = tmp_path / "wrap"
    subprocess.run(
        [str(strata_bin), "build", str(wrap_src), "-o", str(wrap_bin), f"--log-path={wrap_ring}", "--log-size=16k"],
        cwd=ROOT,
        env=env_clean,
        check=True,
    )
    subprocess.run([str(wrap_bin)], capture_output=True, text=True, check=True)
    wt = subprocess.run(
        [str(strata_bin), "log", "tail", "--once", str(wrap_ring)],
        cwd=ROOT,
        env=env_clean,
        capture_output=True,
        text=True,
        check=True,
    )
    wevs = [json.loads(ln) for ln in wt.stdout.splitlines() if ln.strip()]
    assert len(wevs) == 128 and wevs[0]["val"] == 172 and wevs[-1]["val"] == 299

    # 4. File sink + syslog <PRI> prefix + split cmd threshold
    log_file = tmp_path / "prod.log"
    file_bin = tmp_path / "app_file"
    subprocess.run(
        [
            str(strata_bin),
            "build",
            str(app_src),
            "-o",
            str(file_bin),
            f"--log-path={log_file}",
            "--log-level=info",
            "--log-cmd=error",
            "--log-format=syslog",
        ],
        cwd=ROOT,
        env=env_clean,
        check=True,
    )
    rf = subprocess.run([str(file_bin)], capture_output=True, text=True, check=True)
    f_lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(f_lines) == 3
    assert f_lines[0].startswith("<6>{") and f_lines[1].startswith("<4>{") and f_lines[2].startswith("<3>{")
    assert rf.stderr.strip().startswith("<3>{") and "info_n" not in rf.stderr

    # 5. AF_UNIX SOCK_DGRAM sink (non-blocking MSG_DONTWAIT) + dead socket drop count
    sock_path = tmp_path / "log.sock"
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    srv.bind(str(sock_path))
    srv.settimeout(2.0)
    try:
        unix_src = tmp_path / "app_unix.core"
        unix_src.write_text(
            "import std.log\n"
            'log.info("below_thresh")\n'
            'log.warn_i64("sock_hit", 77)\n'
            "exit(0)\n",
            encoding="utf-8",
        )
        unix_bin = tmp_path / "app_unix"
        subprocess.run(
            [
                str(strata_bin),
                "build",
                str(unix_src),
                "-o",
                str(unix_bin),
                f"--log-path=unix:{sock_path}",
                "--log-level=warn",
                "--log-format=syslog",
            ],
            cwd=ROOT,
            env=env_clean,
            check=True,
        )
        subprocess.run([str(unix_bin)], capture_output=True, text=True, check=True)
        raw, _ = srv.recvfrom(1024)
        msg = raw.decode("utf-8")
        assert msg.startswith("<4>{")
        obj = json.loads(msg[3:])
        assert obj["level"] == "warn" and obj["msg"] == "sock_hit" and obj["val"] == 77
    finally:
        srv.close()

    # Dead socket must never crash or block; dropped() increments
    dead_src = tmp_path / "app_dead.core"
    dead_src.write_text(
        "import std.log\n"
        'log.error("no_daemon")\n'
        "print(log.dropped())\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    dead_bin = tmp_path / "app_dead"
    subprocess.run(
        [str(strata_bin), "build", str(dead_src), "-o", str(dead_bin), f"--log-path=unix:{sock_path}", "--log-level=error"],
        cwd=ROOT,
        env=env_clean,
        check=True,
    )
    rd = subprocess.run([str(dead_bin)], capture_output=True, text=True, check=True)
    assert int(rd.stdout.strip()) >= 1

    # 6. Program WITHOUT `import std.log` ignores --log-* safely (0 bytes emitted, file not created)
    no_log_ring = tmp_path / "never.ring"
    no_log_src = tmp_path / "nolog.core"
    no_log_src.write_text("print(123)\nexit(0)\n", encoding="utf-8")
    no_log_bin = tmp_path / "nolog"
    subprocess.run(
        [str(strata_bin), "build", str(no_log_src), "-o", str(no_log_bin), f"--log-path={no_log_ring}", "--log-level=error"],
        cwd=ROOT,
        env=env_clean,
        check=True,
    )
    rn = subprocess.run([str(no_log_bin)], capture_output=True, text=True, check=True)
    assert rn.stdout.strip() == "123"
    assert not no_log_ring.exists()


def test_std_codec_and_std_io_stage0_and_stage2(tmp_path: Path):
    data_file = tmp_path / "io_sample.txt"
    code = (
        "import std.arena\n"
        "import std.codec\n"
        "import std.io\n"
        "import std.sys\n\n"
        "buf b1[128]\nbuf b2[128]\nbuf b3[128]\n"
        "buf wctx[64]\nbuf rctx[64]\nbuf iobuf[16]\nbuf linebuf[128]\n\n"
        'test "endian LE/BE roundtrip" {\n'
        "    s1 = b1[0..128]\n    p = sys.slice_ptr(s1)\n"
        "    codec.wr_u16_le(p, 4660)\n    assert(codec.rd_u16_le(p) == 4660)\n    assert(codec.rd_u16_be(p) == 13330)\n"
        "    codec.wr_u32_be(p + 8, 305419896)\n    assert(codec.rd_u32_be(p + 8) == 305419896)\n"
        "    codec.wr_u64_le(p + 16, 81985529216486895)\n    assert(codec.rd_u64_le(p + 16) == 81985529216486895)\n"
        "    codec.wr_u64_be(p + 24, 81985529216486895)\n    assert(codec.rd_u64_be(p + 24) == 81985529216486895)\n"
        "}\n\n"
        'test "hex and base64 RFC 4648" {\n'
        '    msg = "foobar"\n'
        "    s2 = b2[0..128]\n    s3 = b3[0..128]\n"
        "    p2 = sys.slice_ptr(s2)\n    p3 = sys.slice_ptr(s3)\n"
        "    hl = codec.hex_encode(sys.slice_ptr(msg), msg.len, p2)\n"
        "    assert(hl == 12)\n"
        "    dl = codec.hex_decode(p2, hl, p3)\n"
        "    assert(dl == 6 and arena.rd8(p3) == 102 and arena.rd8(p3 + 5) == 114)\n"
        "    assert(codec.hex_decode(p2, 3, p3) == -1)\n"
        "    el = codec.b64_encode(sys.slice_ptr(msg), 6, p2)\n"
        '    exp = "Zm9vYmFy"\n'
        "    assert(el == 8)\n"
        "    for i in 0..8 { if arena.rd8(p2 + i) != exp[i] { el = -1 } }\n"
        "    assert(el == 8)\n"
        "    bl = codec.b64_decode(p2, el, p3)\n"
        "    assert(bl == 6 and arena.rd8(p3) == 102 and arena.rd8(p3 + 5) == 114)\n"
        '    p_f = "f"\n'
        "    assert(codec.b64_encode(sys.slice_ptr(p_f), 1, p2) == 4)\n"
        '    exp_f = "Zg=="\n'
        "    fok = 1\n"
        "    for i in 0..4 { if arena.rd8(p2 + i) != exp_f[i] { fok = 0 } }\n"
        "    assert(fok == 1)\n"
        "    assert(codec.b64_decode(p2, 4, p3) == 1 and arena.rd8(p3) == 102)\n"
        '    bad_b = "Zg=A"\n'
        "    assert(codec.b64_decode(sys.slice_ptr(bad_b), 4, p3) == -1)\n"
        "}\n\n"
        'test "utf8 RFC 3629 validator" {\n'
        '    ok = "hello"\n'
        "    assert(codec.utf8_is_valid(sys.slice_ptr(ok), ok.len) == 1)\n"
        "    s1 = b1[0..128]\n    p = sys.slice_ptr(s1)\n"
        "    # Valid 2-byte UTF-8: C3 A9 (é)\n"
        "    arena.wr8(p, 195)\n    arena.wr8(p + 1, 169)\n"
        "    assert(codec.utf8_is_valid(p, 2) == 1)\n"
        "    # Invalid overlong: C0 AF\n"
        "    arena.wr8(p, 192)\n    arena.wr8(p + 1, 175)\n"
        "    assert(codec.utf8_is_valid(p, 2) == 0)\n"
        "    # Invalid UTF-16 surrogate: ED A0 80\n"
        "    arena.wr8(p, 237)\n    arena.wr8(p + 1, 160)\n    arena.wr8(p + 2, 128)\n"
        "    assert(codec.utf8_is_valid(p, 3) == 0)\n"
        "}\n\n"
        'test "std.io BufWriter and BufReader read_line" {\n'
        f'    fp = "{data_file}"\n'
        "    fd = file_open(fp, \"w\")\n    assert(fd >= 0)\n"
        "    ws = wctx[0..64]\n    ibs = iobuf[0..16]\n"
        "    wp = sys.slice_ptr(ws)\n    ibp = sys.slice_ptr(ibs)\n"
        "    io.writer_init(wp, fd, ibp, 16)\n"
        '    io.write_str(wp, "alpha\\n")\n'
        "    io.write_i64(wp, -9223372036854775808)\n"
        '    io.write_byte(wp, 10)\n'
        "    assert(io.writer_flush(wp) >= 0)\n"
        "    file_close(fd)\n"
        "    rfd = file_open(fp, \"r\")\n    assert(rfd >= 0)\n"
        "    rs = rctx[0..64]\n    lbs = linebuf[0..128]\n"
        "    rp = sys.slice_ptr(rs)\n    lbp = sys.slice_ptr(lbs)\n"
        "    io.reader_init(rp, rfd, ibp, 16)\n"
        "    assert(io.read_line(rp, lbp, 128) == 5)\n"
        "    assert(arena.rd8(lbp) == 97 and arena.rd8(lbp + 4) == 97)\n"
        "    assert(io.read_line(rp, lbp, 128) == 20)\n"
        "    assert(arena.rd8(lbp) == 45 and arena.rd8(lbp + 19) == 56)\n"
        "    assert(io.read_line(rp, lbp, 128) == -1)\n"
        "    file_close(rfd)\n"
        "}\n"
    )
    _run_both(tmp_path, "codec_io", code, 4)


def test_std_sync_barrier_and_std_channel_stage0_and_stage2(tmp_path: Path):
    code = (
        "import std.atomic\n"
        "import std.channel\n"
        "import std.sync\n"
        "import std.sys\n\n"
        "buf bar[64]\nbuf phase_sum[64]\n"
        "buf ch_hdr[64]\nbuf ch_slots[64]\nbuf recv_sum[64]\n"
        "buf prod_done[64]\n\n"
        "@no_alloc\nfn bar_worker(id: i64) -> i64 {\n"
        "    bs = bar[0..64]\n    ps = phase_sum[0..64]\n"
        "    bp = sys.slice_ptr(bs)\n    pp = sys.slice_ptr(ps)\n"
        "    atomic.add(pp, 1)\n"
        "    sync.barrier_wait(bp)\n"
        "    if atomic.load(pp) < 4 { return -1 }\n"
        "    atomic.add(pp, 10)\n"
        "    sync.barrier_wait(bp)\n"
        "    if atomic.load(pp) != 44 { return -2 }\n"
        "    return 0\n"
        "}\n\n"
        "@no_alloc\nfn producer(id: i64) -> i64 {\n"
        "    hs = ch_hdr[0..64]\n    hp = sys.slice_ptr(hs)\n"
        "    ps = prod_done[0..64]\n    pp = sys.slice_ptr(ps)\n"
        "    i = 1\n"
        "    loop i <= 100 {\n"
        "        channel.chan_send(hp, i)\n"
        "        i += 1\n"
        "    }\n"
        "    if atomic.add(pp, 1) + 1 == 2 {\n"
        "        channel.chan_close(hp)\n"
        "    }\n"
        "    return 0\n"
        "}\n\n"
        "@no_alloc\nfn consumer(id: i64) -> i64 {\n"
        "    hs = ch_hdr[0..64]\n    hp = sys.slice_ptr(hs)\n"
        "    rs = recv_sum[0..64]\n    rp = sys.slice_ptr(rs)\n"
        "    local_out = 0\n"
        "    local_sum = 0\n"
        "    out_slot = rp + (id + 1) * 8\n"
        "    loop channel.chan_recv(hp, out_slot) == 1 {\n"
        "        local_sum += atomic.load(out_slot)\n"
        "    }\n"
        "    atomic.add(rp, local_sum)\n"
        "    return 0\n"
        "}\n\n"
        'test "cyclic Barrier across 4 OS threads (2 phases)" {\n'
        "    bs = bar[0..64]\n    ps = phase_sum[0..64]\n"
        "    bp = sys.slice_ptr(bs)\n    pp = sys.slice_ptr(ps)\n"
        "    sync.barrier_init(bp, 4)\n    atomic.store(pp, 0)\n"
        "    t0 = thread_spawn(bar_worker, 0)\n"
        "    t1 = thread_spawn(bar_worker, 1)\n"
        "    t2 = thread_spawn(bar_worker, 2)\n"
        "    t3 = thread_spawn(bar_worker, 3)\n"
        "    assert(thread_join(t0) == 0)\n"
        "    assert(thread_join(t1) == 0)\n"
        "    assert(thread_join(t2) == 0)\n"
        "    assert(thread_join(t3) == 0)\n"
        "    assert(atomic.load(pp) == 44)\n"
        "}\n\n"
        'test "bounded MPMC channel (2 producers, 2 consumers, cap=8)" {\n'
        "    hs = ch_hdr[0..64]\n    ss = ch_slots[0..64]\n"
        "    rs = recv_sum[0..64]\n    ps = prod_done[0..64]\n"
        "    hp = sys.slice_ptr(hs)\n    sp = sys.slice_ptr(ss)\n"
        "    rp = sys.slice_ptr(rs)\n    pp = sys.slice_ptr(ps)\n"
        "    assert(channel.chan_init(hp, sp, 8) == 0)\n"
        "    atomic.store(rp, 0)\n    atomic.store(pp, 0)\n"
        "    c0 = thread_spawn(consumer, 0)\n"
        "    c1 = thread_spawn(consumer, 1)\n"
        "    p0 = thread_spawn(producer, 0)\n"
        "    p1 = thread_spawn(producer, 1)\n"
        "    thread_join(p0)\n    thread_join(p1)\n"
        "    thread_join(c0)\n    thread_join(c1)\n"
        "    assert(atomic.load(rp) == 10100)\n"
        "    assert(channel.chan_is_closed(hp) == 1)\n"
        "    assert(channel.chan_len(hp) == 0)\n"
        "}\n"
    )
    _run_both(tmp_path, "barrier_chan", code, 2)


def test_auto_flight_recorder_in_strata_test_and_json(tmp_path: Path):
    """Importing std.log automatically captures logs per test block and dumps JSONL only on failure."""
    stratac = ROOT / "build" / "stratac"
    if not stratac.exists():
        pytest.skip("bootstrap binaries not built")

    src = tmp_path / "auto_log_test.core"
    src.write_text(
        "import std.log\n\n"
        'test "passing test stays silent" {\n'
        '    log.info("silent_ok")\n'
        "    assert(1 == 1)\n"
        "}\n\n"
        'test "failing test auto dumps flight recorder" {\n'
        '    log.info("step_1")\n'
        '    log.warn_i64("bad_val", 99)\n'
        "    assert(1 == 2)\n"
        "}\n",
        encoding="utf-8",
    )

    # Stage 2 native --test
    out2 = tmp_path / "auto_log_s2"
    subprocess.run([str(stratac), "--test", str(src), str(out2)], cwd=ROOT, check=True)
    r2 = subprocess.run([str(out2)], capture_output=True, text=True)
    assert r2.returncode != 0
    assert "PASS passing test stays silent" in r2.stdout
    assert "FAIL failing test auto dumps flight recorder" in r2.stdout
    assert "silent_ok" not in r2.stderr
    assert "step_1" in r2.stderr
    assert '"msg":"bad_val","val":99' in r2.stderr

    # Stage 0 Python strata test --json includes parsed "logs" array on failure
    env0 = {"STRATA_PYTHON": "1", "PYTHONPATH": str(ROOT / "src"), "PATH": os.environ.get("PATH", "")}
    r0 = subprocess.run(
        [str(ROOT / "strata"), "test", "--json", str(src)],
        cwd=ROOT,
        env=env0,
        capture_output=True,
        text=True,
    )
    assert r0.returncode != 0
    data = json.loads(r0.stdout)
    assert data["ok"] is False
    assert data["tests"]["passed"] == 1
    assert data["tests"]["failed"] == 1
    logs = data["tests"].get("logs", [])
    assert len(logs) == 2
    assert logs[0]["level"] == "info" and logs[0]["msg"] == "step_1"
    assert logs[1]["level"] == "warn" and logs[1]["msg"] == "bad_val" and logs[1]["val"] == 99


def test_debugger_logs_command_captures_std_log(tmp_path: Path):
    """strata debug executes std.log calls without crashing and exposes them via 'logs'."""
    import io
    from strata.interp.debugger import debug_core2
    from strata.pipeline import compile_all_layers

    code = (
        "import std.log\n"
        "fn work(x: i64) -> i64 {\n"
        '    log.info("enter_work")\n'
        '    log.warn_i64("temp", x)\n'
        "    return x + 1\n"
        "}\n"
        "r = work(95)\n"
        "exit(r)\n"
    )
    res = compile_all_layers(code, filename="dbg_log.core", base_dir=ROOT, debug=True)
    stdin = io.StringIO("b 8\nc\nlogs\nc\n")
    stdout = io.StringIO()
    rc = debug_core2(res["core2"], code, "dbg_log.core", stdin=stdin, stdout=stdout)
    out = stdout.getvalue()
    assert rc == 96
    assert "[INFO]" in out and "enter_work" in out
    assert "[WARN]" in out and "temp" in out and "val=95" in out
