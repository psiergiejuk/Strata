from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.backend.x86_64 import encode_cpuid_has_avx2
from strata.pipeline import compile_all_layers
from strata.xray.printer import render_layer

ROOT = Path(__file__).resolve().parents[2]


def _build_and_run(tmp_path: Path, src: str, name: str, *, force_no_avx2: bool = False) -> subprocess.CompletedProcess[str]:
    layers = compile_all_layers(src, filename=f"{name}.core")
    raw = emit_from_core0(layers["core0"])
    if force_no_avx2:
        cpuid_bytes = encode_cpuid_has_avx2()
        assert cpuid_bytes in raw, "expected CpuidHasAvx2 sequence in emitted ELF64"
        # Patch probe in place to return rax = 0 (nop-padded to identical length) to exercise scalar fallback.
        fake_no_avx2 = b"\x31\xc0" + b"\x90" * (len(cpuid_bytes) - 2)
        raw = raw.replace(cpuid_bytes, fake_no_avx2)
    exe = tmp_path / name
    exe.write_bytes(raw)
    exe.chmod(0o755)
    return subprocess.run([str(exe)], capture_output=True, text=True, check=False)


def test_cpuid_avx2_gas_parity_and_scalar_fallback(tmp_path: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from differential.gas_oracle import assemble_text_bytes, core1_to_gas

    # Exercise both SoACount (const and column-vs-column, exact multiple of 4 and odd tail) and SoASum.
    src = (
        "table s1[16] {\n  a: i64\n  b: i64\n}\n"
        "table s2[19] {\n  v: i64\n}\n"
        "i = 0\n"
        "loop i < 16 {\n  s1.a[i] = i * 3\n  s1.b[i] = 20\n  i = i + 1\n}\n"
        "j = 0\n"
        "loop j < 19 {\n  s2.v[j] = j + 1\n  j = j + 1\n}\n"
        "print(s1.count(a > b))\n"
        "print(s1.count(a > 15))\n"
        "print(s1.sum(a))\n"
        "print(s2.count(v > 10))\n"
        "print(s2.sum(v))\n"
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="cpuid_fb.core")
    c1_insns = layers["core1"]["instructions"]
    assert any(i["node"] == "CpuidHasAvx2" for i in c1_insns)
    assert encode_cpuid_has_avx2() in assemble_text_bytes(core1_to_gas(layers["core1"]))

    expected = [
        str(sum(1 for i in range(16) if i * 3 > 20)),
        str(sum(1 for i in range(16) if i * 3 > 15)),
        str(sum(i * 3 for i in range(16))),
        str(sum(1 for j in range(19) if j + 1 > 10)),
        str(sum(j + 1 for j in range(19))),
    ]

    r_avx = _build_and_run(tmp_path, src, "cpuid_avx2", force_no_avx2=False)
    assert r_avx.returncode == 0, r_avx.stderr
    assert r_avx.stdout.strip().splitlines() == expected

    r_fb = _build_and_run(tmp_path, src, "cpuid_scalar_fb", force_no_avx2=True)
    assert r_fb.returncode == 0, r_fb.stderr
    assert r_fb.stdout.strip().splitlines() == expected


def test_std_sha256_crypto_json_file_helpers(tmp_path: Path) -> None:
    s_in = tmp_path / "src.txt"
    s_out = tmp_path / "dst.txt"
    s_in.write_text("hello-strata-copy\n")

    src = (
        "import std.crypto\n"
        "import std.file\n"
        "import std.json\n"
        "import std.sha256\n"
        "import std.sys\n"
        'msg = "abc"\n'
        "sha256.sha256_mem(sys.slice_ptr(msg), msg.len)\n"
        "print(sha256.out_byte(0))\n"
        "print(sha256.out_byte(31))\n"
        "print(crypto.hex_nibble(10))\n"
        "print(crypto.hex_val(70))\n"
        "print(crypto.hex_val(122))\n"
        "print(json.needs_escape(34))\n"
        "print(json.needs_escape(65))\n"
        "print(json.escape_code(10))\n"
        "print(json.escape_code(1))\n"
        f'print(file.copy_file("{s_in}", "{s_out}"))\n'
        "exit(0)\n"
    )
    res = _build_and_run(tmp_path, src, "std_helpers")
    assert res.returncode == 0, res.stderr
    dig = hashlib.sha256(b"abc").digest()
    assert res.stdout.strip().splitlines() == [
        str(dig[0]),
        str(dig[31]),
        str(ord("a")),
        "15",
        "-1",
        "1",
        "0",
        str(ord("n")),
        "-1",
        str(len("hello-strata-copy\n")),
    ]
    assert s_out.read_text() == "hello-strata-copy\n"


def test_strata_common_int64_min_and_json_escape(tmp_path: Path) -> None:
    stratac = ROOT / "build" / "stratac"
    if not stratac.exists():
        import pytest

        pytest.skip("requires 'make bootstrap'")
    (tmp_path / "strata_common.core").write_text((ROOT / "tools" / "strata_common.core").read_text())
    prog = tmp_path / "jtest.core"
    prog.write_text(
        "import strata_common\n"
        "strata_common.j_reset()\n"
        "strata_common.j_int(-9223372036854775807 - 1)\n"
        "strata_common.j_ch(10)\n"
        'strata_common.j_str_escaped("a\\"b\\\\c\\n\\t")\n'
        "strata_common.j_ch(10)\n"
        "strata_common.j_ch_escaped(1)\n"
        "strata_common.j_flush(1)\n"
        "exit(0)\n"
    )
    exe = tmp_path / "jtest"
    comp = subprocess.run([str(stratac), str(prog), str(exe)], cwd=ROOT, capture_output=True, text=True)
    assert comp.returncode == 0, comp.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert run.stdout == '-9223372036854775808\na\\"b\\\\c\\n\\t\n\\u0001'


def test_xray_soa_loop_avx2_hint() -> None:
    soa_src = (ROOT / "examples" / "table_soa.core").read_text()
    layers = compile_all_layers(soa_src, filename="table_soa.core")
    text = render_layer(layers["core2"])
    assert "table.count/sum/min/max for AVX2" in text


def test_native_features_check_xray_zero_python_and_windows_net_guard(tmp_path: Path) -> None:
    import json
    import os
    import pytest

    launcher = ROOT / "build" / "strata"
    stratac = ROOT / "build" / "stratac"
    if not launcher.exists() or not stratac.exists():
        pytest.skip("requires 'make bootstrap'")

    no_py_env = {**os.environ, "PATH": "/nonexistent"}

    # 1) Native `features` is byte-identical to Python CLI and works without python3 on PATH.
    r_py = subprocess.run(
        [sys.executable, "-m", "strata.cli", "features"],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        check=True,
    )
    r_nat = subprocess.run([str(launcher), "features"], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert r_nat.stdout == r_py.stdout

    # 2) Native `check --native [--json]` and `xray --native` work with zero Python and emit no output file.
    sample = ROOT / "examples" / "telemetry_engine.core"
    rc = subprocess.run([str(launcher), "check", "--native", str(sample)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert rc.stdout.startswith("OK (")
    rcj = subprocess.run([str(launcher), "check", "--native", "--json", str(sample)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    parsed = json.loads(rcj.stdout)
    assert parsed["ok"] is True and parsed["command"] == "check" and parsed["simd_vectorized"] == 1

    rx = subprocess.run([str(launcher), "xray", "--native", str(sample)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "STRATA X-RAY (Stage 2 Native)" in rx.stdout

    # 3) Bad `import "..."` fails cleanly with exit code 1 and writes no output file.
    bad = tmp_path / "bad_imp.core"
    bad_out = tmp_path / "bad_out"
    bad.write_text('import "bad.core"\nexit(0)\n')
    rbj = subprocess.run([str(launcher), "check", "--native", "--json", str(bad)], cwd=ROOT, env=no_py_env, capture_output=True, text=True)
    assert rbj.returncode == 1
    assert json.loads(rbj.stdout)["ok"] is False
    rbb = subprocess.run([str(stratac), str(bad), str(bad_out)], cwd=ROOT, env=no_py_env, capture_output=True, text=True)
    assert rbb.returncode == 1
    assert not bad_out.exists()

    # 4) Linux-only std.net / std.sys functions fail loudly on windows-x86_64.
    win_res = subprocess.run(
        [sys.executable, "-m", "strata.cli", "build", "--target", "windows-x86_64", str(ROOT / "examples" / "http_server.core"), "-o", str(tmp_path / "http.exe")],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
    )
    assert win_res.returncode == 1
    assert "std__net__tcp_listen" in win_res.stderr


def test_native_verify_bench_and_file_read_to_fixes(tmp_path: Path) -> None:
    import hashlib
    import json
    import os
    import pytest

    launcher = ROOT / "build" / "strata"
    stratac = ROOT / "build" / "stratac"
    if not launcher.exists() or not stratac.exists():
        pytest.skip("requires 'make bootstrap'")

    no_py_env = {**os.environ, "PATH": "/nonexistent"}
    sample = ROOT / "examples" / "telemetry_engine.core"

    # 1) Native `verify --native [--json]` with zero Python + exact SHA-256 parity
    ref_bin = tmp_path / "tel_ref"
    subprocess.run([str(stratac), str(sample), str(ref_bin)], cwd=ROOT, env=no_py_env, check=True)
    expected_sha = hashlib.sha256(ref_bin.read_bytes()).hexdigest()

    rv_txt = subprocess.run([str(launcher), "verify", "--native", str(sample)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "STRATA VERIFICATION REPORT (Stage 2 Native)" in rv_txt.stdout
    assert "[STATIC PROOF] W^X ELF64: PASS" in rv_txt.stdout
    assert "[TESTED] Built-in tests: PASS" in rv_txt.stdout

    rv_json = subprocess.run([str(launcher), "verify", "--native", "--json", str(sample)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    rep = json.loads(rv_json.stdout)
    assert rep["ok"] is True and rep["passed"] is True and rep["command"] == "verify"
    assert rep["wx_elf64"]["passed"] is True and rep["wx_elf64"]["rwx_segments"] == 0
    assert rep["reproducible"]["passed"] is True and rep["reproducible"]["sha256"] == expected_sha
    assert rep["simd"]["vectorized"] == 1
    assert rep["tests"]["passed"] is True and rep["tests"]["count"] == 2

    # 2) Native `bench --native [--json]` with zero Python + 0-byte production stripping
    bsrc = tmp_path / "bench_demo.core"
    bsrc.write_text(
        "fn work(n: i64) -> i64 {\n"
        "  s = 0\n"
        "  for i in 0..n { s += i }\n"
        "  return s\n"
        "}\n"
        'benchmark "secret_bench_marker" { r = work(100) }\n'
        "exit(0)\n"
    )
    bprod = tmp_path / "bprod"
    subprocess.run([str(stratac), str(bsrc), str(bprod)], cwd=ROOT, env=no_py_env, check=True)
    assert b"secret_bench_marker" not in bprod.read_bytes()

    rb_txt = subprocess.run([str(launcher), "bench", "--native", str(bsrc)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "BENCH secret_bench_marker:" in rb_txt.stdout and "ns (1000 iters)" in rb_txt.stdout
    rb_json = subprocess.run([str(launcher), "bench", "--native", "--json", str(bsrc)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    bp = json.loads(rb_json.stdout)
    assert bp["ok"] is True and bp["command"] == "bench" and len(bp["output"]) == 1

    # 3) `std.file.write_text` (Stage 2 slice-var bug fix), `copy_file(p, p)` guard, and `file_read_to` error return (-1)
    fsrc = tmp_path / "file_fix.core"
    target = tmp_path / "keep.txt"
    fsrc.write_text(
        "import std.file\n"
        f'p = "{target}"\n'
        'file.write_text(p, "KEEP_ME_SAFE")\n'
        "print(file.copy_file(p, p))\n"
        "print(file_read_to(99, 1))\n"
        "exit(0)\n"
    )
    for label, cmd in [
        ("stage2", [str(stratac), str(fsrc), str(tmp_path / "ff_s2")]),
        ("stage0", [sys.executable, "-m", "strata.cli", "build", str(fsrc), "-o", str(tmp_path / "ff_s0")]),
    ]:
        env = no_py_env if label == "stage2" else {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        subprocess.run(cmd, cwd=ROOT, env=env, check=True)
        out_bin = tmp_path / ("ff_s2" if label == "stage2" else "ff_s0")
        rr = subprocess.run([str(out_bin)], capture_output=True, text=True, check=True)
        assert rr.stdout.splitlines() == ["-1", "-1"], (label, rr.stdout)
        assert target.read_text() == "KEEP_ME_SAFE", label

    # 4) Stage 0 smoke test for `tools/strata_common.core` JSON escaping + INT64_MIN + basename
    csrc = tmp_path / "common_chk.core"
    csrc.write_text(
        "import strata_common\n"
        "strata_common.j_reset()\n"
        'strata_common.j_str_escaped("a\\"b\\nc")\n'
        "strata_common.j_ch(124)\n"
        "strata_common.j_int(-9223372036854775807 - 1)\n"
        "strata_common.j_ch(124)\n"
        'strata_common.j_basename("/x/y/z.core")\n'
        "strata_common.j_ch(10)\n"
        "strata_common.j_flush(1)\n"
        "exit(0)\n"
    )
    common_bin = tmp_path / "common_s0"
    (tmp_path / "strata_common.core").write_text((ROOT / "tools" / "strata_common.core").read_text())
    subprocess.run(
        [sys.executable, "-m", "strata.cli", "build", str(csrc), "-o", str(common_bin)],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        check=True,
    )
    cr = subprocess.run([str(common_bin)], capture_output=True, text=True, check=True)
    assert cr.stdout == 'a\\"b\\nc|-9223372036854775808|z.core\n'


def test_native_mutate_default_brt_and_wait4_r10_abi(tmp_path: Path) -> None:
    import json
    import os
    import pytest

    launcher = ROOT / "build" / "strata"
    stratac = ROOT / "build" / "stratac"
    mutator = ROOT / "build" / "strata-mutate"
    if not launcher.exists() or not stratac.exists() or not mutator.exists():
        pytest.skip("requires 'make bootstrap'")

    no_py_env = {**os.environ, "PATH": "/nonexistent"}

    # 1) Default build/run/test run natively with zero Python (no --native flag required).
    app = tmp_path / "def_app.core"
    app_bin = tmp_path / "def_app"
    app.write_text(
        "fn double(x: i64) -> i64 = x * 2\n"
        "print(double(21))\n"
        'test "double works" { assert(double(21) == 42) }\n'
    )
    subprocess.run([str(launcher), "build", str(app), "-o", str(app_bin)], cwd=ROOT, env=no_py_env, check=True)
    assert subprocess.run([str(app_bin)], capture_output=True, text=True, check=True).stdout == "42\n"
    assert subprocess.run([str(launcher), "run", str(app)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True).stdout == "42\n"
    tr = subprocess.run([str(launcher), "test", str(app)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "PASS double works" in tr.stdout

    # 2) Native `mutate` (strong 100%, weak survivor, infinite-loop timeout) with zero Python.
    strong = tmp_path / "strong.core"
    strong.write_text(
        "fn clamp_positive(x: i64, limit: i64) -> i64 {\n"
        "  if x <= 0 { return 0 }\n"
        "  if x >= limit { return limit }\n"
        "  return x + 1\n"
        "}\n"
        'test "kills all" {\n'
        "  assert(clamp_positive(-5, 10) == 0)\n"
        "  assert(clamp_positive(0, 10) == 0)\n"
        "  assert(clamp_positive(1, 10) == 2)\n"
        "  assert(clamp_positive(10, 10) == 10)\n"
        "  assert(clamp_positive(15, 10) == 10)\n"
        "}\n"
    )
    rs = subprocess.run([str(launcher), "mutate", "--json", "--min-score", "100", str(strong)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    rsj = json.loads(rs.stdout)
    assert rsj["ok"] is True and rsj["mutants_tested"] == 3 and rsj["survived"] == 0 and rsj["mutation_score"] == 100.0

    weak = tmp_path / "weak.core"
    weak.write_text(
        "fn is_adult(age: i64) -> i64 {\n"
        "  if age >= 18 { return 1 }\n"
        "  return 0\n"
        "}\n"
        'test "misses 18" {\n'
        "  assert(is_adult(10) == 0)\n"
        "  assert(is_adult(25) == 1)\n"
        "}\n"
    )
    rw = subprocess.run([str(launcher), "mutate", "--json", "--min-score", "100", str(weak)], cwd=ROOT, env=no_py_env, capture_output=True, text=True)
    assert rw.returncode == 1
    rwj = json.loads(rw.stdout)
    assert rwj["survived"] == 1 and rwj["survivors"][0]["original"] == ">=" and rwj["survivors"][0]["mutated"] == ">"

    spin = tmp_path / "spin.core"
    spin.write_text(
        "fn loop_n(n: i64) -> i64 {\n"
        "  i = 0\n"
        "  loop i < n { i = i + 1 }\n"
        "  return i\n"
        "}\n"
        'test "terminates" { assert(loop_n(3) == 3) }\n'
    )
    rt = subprocess.run([str(launcher), "mutate", "--json", str(spin)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    rtj = json.loads(rt.stdout)
    assert rtj["killed"] == 2 and rtj["timeouts"] >= 1 and rtj["mutation_score"] == 100.0


def test_native_fetch_and_git_fallback(tmp_path: Path):
    """Pure-STRATA build/strata-fetch matches Python strata.lock/JSON byte-for-byte with PATH=/nonexistent."""
    import json
    import os
    from strata.project import compute_core_tree_sha256

    launcher = ROOT / "build" / "strata"
    fetch_bin = ROOT / "build" / "strata-fetch"
    if not launcher.exists() or not fetch_bin.exists():
        pytest.skip("bootstrap binaries not built")

    no_py_env = {"PATH": "/nonexistent"}
    py_env = {"STRATA_PYTHON": "1", "PYTHONPATH": str(ROOT / "src"), "PATH": os.environ.get("PATH", "")}

    pkg = tmp_path / "mymath"
    (pkg / "sub").mkdir(parents=True)
    (pkg / ".git").mkdir()
    (pkg / ".git" / "ignored.core").write_text("pub fn bad() -> i64 { return 999 }\n", encoding="utf-8")
    (pkg / "lib.core").write_text(
        "@pure\npub fn double(x: i64) -> i64 { return x * 2 }\n" + ("# pad line\n" * 24),
        encoding="utf-8",
    )
    (pkg / "sub" / "extra.core").write_text("@pure\npub fn inc(x: i64) -> i64 { return x + 1 }\n", encoding="utf-8")
    (pkg / "README.txt").write_text("ignored\n", encoding="utf-8")
    os.symlink(pkg / "lib.core", pkg / "sym.core")
    os.symlink(pkg / "sub", pkg / "sym_dir")
    sha_mymath = compute_core_tree_sha256(pkg)

    alpha = tmp_path / "alpha"
    alpha.mkdir()
    (alpha / "empty.core").write_text("", encoding="utf-8")
    sha_alpha = compute_core_tree_sha256(alpha)

    app = tmp_path / "app"
    app.mkdir()
    (app / "strata.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\nentry = "main.core"\n\n'
        "[dependencies]\n"
        f'mymath = {{ path = "../mymath", sha256 = "{sha_mymath}" }}\n'
        f'alpha = {{ path = "../alpha", sha256 = "{sha_alpha}" }}\n',
        encoding="utf-8",
    )

    p_res = subprocess.run([str(launcher), "fetch", "--json"], cwd=app, env=py_env, capture_output=True, text=True, check=True)
    py_lock = (app / "strata.lock").read_text(encoding="utf-8")
    (app / "strata.lock").unlink()

    n_res = subprocess.run([str(launcher), "fetch", "--json"], cwd=app, env=no_py_env, capture_output=True, text=True, check=True)
    nat_lock = (app / "strata.lock").read_text(encoding="utf-8")
    assert nat_lock == py_lock
    assert json.loads(n_res.stdout) == json.loads(p_res.stdout)

    # Plain-text output
    t_res = subprocess.run([str(launcher), "fetch"], cwd=app, env=no_py_env, capture_output=True, text=True, check=True)
    assert t_res.stdout == "Fetched 2 dependencies -> strata.lock\n"

    # Tamper detection
    (pkg / "sub" / "extra.core").write_text("@pure\npub fn inc(x: i64) -> i64 { return x + 2 }\n", encoding="utf-8")
    bad = subprocess.run([str(launcher), "fetch", "--json"], cwd=app, env=no_py_env, capture_output=True, text=True)
    assert bad.returncode == 1
    bj = json.loads(bad.stdout)
    assert bj["ok"] is False and "SHA-256 mismatch" in bj["error"]

    # Missing dependency
    (app / "strata.toml").write_text('[project]\nname = "m"\n[dependencies]\nghost = { path = "../nope" }\n', encoding="utf-8")
    miss = subprocess.run([str(launcher), "fetch", "--json"], cwd=app, env=no_py_env, capture_output=True, text=True)
    assert miss.returncode == 1 and "not found" in json.loads(miss.stdout)["error"]

    # Empty dependencies match Python byte-for-byte
    (app / "strata.toml").write_text('[project]\nname = "empty"\nversion = "0.1.0"\nentry = "main.core"\n', encoding="utf-8")
    subprocess.run([str(launcher), "fetch", "--json"], cwd=app, env=py_env, capture_output=True, text=True, check=True)
    py_elock = (app / "strata.lock").read_text(encoding="utf-8")
    (app / "strata.lock").unlink()
    subprocess.run([str(launcher), "fetch", "--json"], cwd=app, env=no_py_env, capture_output=True, text=True, check=True)
    assert (app / "strata.lock").read_text(encoding="utf-8") == py_elock

    # git= dependency returns sentinel 75 from strata-fetch so build/strata falls back to Stage 0
    git_dir = tmp_path / "gitproj"
    git_dir.mkdir()
    (git_dir / "strata.toml").write_text(
        '[project]\nname = "g"\n[dependencies]\nfoo = { git = "https://example.invalid/foo.git", rev = "abc123" }\n',
        encoding="utf-8",
    )
    gr = subprocess.run([str(fetch_bin), "--json"], cwd=git_dir, env=no_py_env, capture_output=True, text=True)
    assert gr.returncode == 75


def test_patch7_zero_python_default_commands(tmp_path: Path):
    """Default check/xray/verify (text), bench [--json], clean [--json], sign/verify-sig (text), inspect (text) run with zero Python."""
    import json

    launcher = ROOT / "build" / "strata"
    if not launcher.exists():
        pytest.skip("bootstrap binaries not built")

    no_py_env = {"PATH": "/nonexistent"}
    ex = ROOT / "examples" / "telemetry_engine.core"
    hello = ROOT / "examples" / "hello.core"

    # check (text default)
    rc = subprocess.run([str(launcher), "check", str(ex)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "AVX2 SIMD loops" in rc.stdout

    # xray (text default)
    rx = subprocess.run([str(launcher), "xray", str(ex)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "STRATA X-RAY (Stage 2 Native)" in rx.stdout

    # verify (text default)
    rv = subprocess.run([str(launcher), "verify", str(hello)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "W^X ELF64: PASS" in rv.stdout and "Reproducible build: PASS" in rv.stdout

    # bench [--json] (default)
    rb = subprocess.run([str(launcher), "bench", "--json", str(hello)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    rbj = json.loads(rb.stdout)
    assert rbj["ok"] is True and rbj["command"] == "bench" and rbj["compiler"] == "stratac-stage2"

    # sign / verify-sig (text mode, clean stderr on mismatch)
    sig_bin = tmp_path / "app.bin"
    sig_bin.write_bytes(b"hello-strata-binary-payload")
    rs = subprocess.run([str(launcher), "sign", str(sig_bin), "--key", "k7"], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert rs.stdout.startswith("SIGNED app.bin -> app.bin.sig (sha256:")
    rv_ok = subprocess.run([str(launcher), "verify-sig", str(sig_bin), "--key", "k7"], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "VERIFIED app.bin (HMAC-SHA256 OK," in rv_ok.stdout
    rv_bad = subprocess.run([str(launcher), "verify-sig", str(sig_bin), "--key", "wrong"], cwd=ROOT, env=no_py_env, capture_output=True, text=True)
    assert rv_bad.returncode == 1 and rv_bad.stderr.strip() == "TAMPERED / SIGNATURE MISMATCH: app.bin"

    # inspect (text mode on SUEF v1)
    univ = tmp_path / "u.bin"
    subprocess.run([str(launcher), "build", "--target", "universal-x86_64", str(hello), "-o", str(univ)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    ri = subprocess.run([str(launcher), "inspect", str(univ)], cwd=ROOT, env=no_py_env, capture_output=True, text=True, check=True)
    assert "SUEF v1: u.bin" in ri.stdout and "windows-x86_64" in ri.stdout and "linux-x86_64" in ri.stdout

    # clean --json (removed=true with /bin/rm, removed=false with PATH=/nonexistent)
    proj = tmp_path / "proj"
    (proj / "build").mkdir(parents=True)
    (proj / "strata.toml").write_text('[project]\nname = "p"\nversion = "0.1.0"\nentry = "main.core"\n', encoding="utf-8")
    cl1 = subprocess.run([str(launcher), "clean", "--json"], cwd=proj, env={"PATH": "/bin:/usr/bin"}, capture_output=True, text=True, check=True)
    cj1 = json.loads(cl1.stdout)
    assert cj1["ok"] is True and cj1["command"] == "clean" and cj1["removed"] is True and cj1["output_dir"] == str(proj / "build")
    cl2 = subprocess.run([str(launcher), "clean", "--json"], cwd=proj, env=no_py_env, capture_output=True, text=True, check=True)
    cj2 = json.loads(cl2.stdout)
    assert cj2["ok"] is True and cj2["removed"] is False
