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
        'log.info("step 1")\n'
        'log.error_i64("got", 522)\n'
        "log.test_end(0)\n"  # FAIL: auto-dump to stderr!
        "log.set_json(1)\n"
        "log.test_begin()\n"
        'log.info_i64("json_val", -42)\n'
        "log.test_end(0)\n"
        "# Wrap-around ring buffer test (135 events -> count=128, dropped=7)\n"
        "log.set_json(0)\n"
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
    assert "[INFO]  step 1" in r2.stderr
    assert "[ERROR] got=522" in r2.stderr
    # Verify JSON log line parses cleanly
    json_lines = [ln for ln in r2.stderr.splitlines() if ln.startswith("{")]
    assert len(json_lines) == 1
    obj = json.loads(json_lines[0])
    assert obj["level"] == "info" and obj["msg"] == "json_val" and obj["val"] == -42

    # Also verify Stage 0 produces identical output & diagnostics
    env0 = {"STRATA_PYTHON": "1", "PYTHONPATH": str(ROOT / "src"), "PATH": os.environ.get("PATH", "")}
    r0 = subprocess.run([str(ROOT / "strata"), "run", str(src)], cwd=ROOT, env=env0, capture_output=True, text=True, check=True)
    assert r0.stdout.splitlines() == ["0", "128", "7"]
    assert "boot" not in r0.stderr and "--- captured log (2 events) ---" in r0.stderr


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
