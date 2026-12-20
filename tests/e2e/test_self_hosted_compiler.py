from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.pipeline import compile_all_layers

REPO_ROOT = Path(__file__).resolve().parents[2]
STRATAC_SRC = REPO_ROOT / "compiler" / "stratac.core"


def _build_stratac(tmp_path: Path) -> Path:
    src = STRATAC_SRC.read_text(encoding="utf-8")
    layers = compile_all_layers(src, filename="stratac.core", base_dir=STRATAC_SRC.parent)
    exe = tmp_path / "stratac"
    exe.write_bytes(emit_from_core0(layers["core0"]))
    exe.chmod(0o755)
    return exe


def test_stratac_compiles_hello_world(tmp_path: Path):
    stratac = _build_stratac(tmp_path)
    in_src = tmp_path / "hello.core"
    out_bin = tmp_path / "hello"
    in_src.write_text('print("Hello from stratac!")\nexit(0)\n', encoding="utf-8")

    comp = subprocess.run([str(stratac), str(in_src), str(out_bin)], capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"stratac failed: {comp.stdout} {comp.stderr}"
    assert out_bin.exists()

    if shutil.which("readelf"):
        re_res = subprocess.run(["readelf", "-h", str(out_bin)], capture_output=True, text=True, check=False)
        assert re_res.returncode == 0
        assert "ELF64" in re_res.stdout
        assert "Advanced Micro Devices X86-64" in re_res.stdout

    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 0
    assert run.stdout == "Hello from stratac!\n"


def test_stratac_compiles_variables_and_arithmetic(tmp_path: Path):
    stratac = _build_stratac(tmp_path)
    in_src = tmp_path / "math.core"
    out_bin = tmp_path / "math_bin"
    in_src.write_text(
        "# Self-hosted arithmetic test\n"
        "x = 10\n"
        "y = (x + 5) * 3 - 4 / 2\n"
        'print("Math OK")\n'
        "exit(y)\n",
        encoding="utf-8",
    )

    comp = subprocess.run([str(stratac), str(in_src), str(out_bin)], capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"stratac failed: {comp.stdout} {comp.stderr}"

    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 43
    assert run.stdout == "Math OK\n"


def test_stratac_compiles_if_loop_bitwise_and_hex(tmp_path: Path):
    stratac = _build_stratac(tmp_path)
    in_src = tmp_path / "ctrl.core"
    out_bin = tmp_path / "ctrl_bin"
    in_src.write_text(
        "i = 0\n"
        "total = 0\n"
        "loop i < 20 {\n"
        "  i = i + 1\n"
        "  if (i & 1) == 0 {\n"
        "    continue\n"
        "  }\n"
        "  if i > 10 {\n"
        "    break\n"
        "  }\n"
        "  total = total + i\n"
        "}\n"
        "mask = (0x1234 >> 8) & 0xFF\n"
        "if total == 25 and mask == 18 {\n"
        '  print("CTRL OK")\n'
        "  exit(total + mask)\n"
        "} else {\n"
        '  print("FAIL")\n'
        "  exit(1)\n"
        "}\n",
        encoding="utf-8",
    )

    comp = subprocess.run([str(stratac), str(in_src), str(out_bin)], capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"stratac failed: {comp.stdout} {comp.stderr}"

    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 43  # 25 + 18
    assert run.stdout == "CTRL OK\n"


def test_stratac_compiles_recursive_functions(tmp_path: Path):
    stratac = _build_stratac(tmp_path)
    in_src = tmp_path / "fns.core"
    out_bin = tmp_path / "fns_bin"
    in_src.write_text(
        "fn add3(a: i64, b: i64, c: i64) -> i64 {\n"
        "  return a + b + c\n"
        "}\n"
        "fn fib(n: i64) -> i64 {\n"
        "  if n <= 1 {\n"
        "    return n\n"
        "  }\n"
        "  return fib(n - 1) + fib(n - 2)\n"
        "}\n"
        "r = fib(10) + add3(1, 2, 3)\n"
        'print("FN OK")\n'
        "exit(r)\n",
        encoding="utf-8",
    )

    comp = subprocess.run([str(stratac), str(in_src), str(out_bin)], capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"stratac failed: {comp.stdout} {comp.stderr}"

    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 61  # 55 + 6
    assert run.stdout == "FN OK\n"


def test_stage1_full_self_hosting_bootstrap_fixed_point(tmp_path: Path):
    """True Stage 1 bootstrap:
    stratac0 (built by Python) -> compiles stratac.core -> stratac1
    stratac1 (100% self-hosted) -> compiles stratac.core -> stratac2
    Verify stratac1 == stratac2 byte-for-byte, and stratac2 compiles & runs programs!
    """
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    stratac2 = tmp_path / "stratac2"

    # Stage 1: stratac0 compiles stratac.core -> stratac1
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], capture_output=True, text=True, check=False)
    assert c1.returncode == 0, f"Stage 1 failed: {c1.stdout} {c1.stderr}"
    assert stratac1.exists()

    # Stage 2: stratac1 (self-hosted!) compiles stratac.core -> stratac2
    c2 = subprocess.run([str(stratac1), str(STRATAC_SRC), str(stratac2)], capture_output=True, text=True, check=False)
    assert c2.returncode == 0, f"Stage 2 failed: {c2.stdout} {c2.stderr}"
    assert stratac2.exists()

    # Bit-for-bit reproducible self-hosting fixed point!
    assert stratac1.read_bytes() == stratac2.read_bytes()

    # Stage 2.1: verify self-hosted binary enforces strict W^X (R E + RW, never RWE!)
    if shutil.which("readelf"):
        ph = subprocess.run(["readelf", "-l", str(stratac1)], capture_output=True, text=True, check=False)
        assert ph.returncode == 0
        assert "RWE" not in ph.stdout
        assert "R E" in ph.stdout
        assert "RW " in ph.stdout

    # Smoke-test stratac2 by compiling a recursive program using const, char literals, and +=
    prog_src = tmp_path / "fib_stage2.core"
    prog_bin = tmp_path / "fib_stage2"
    prog_src.write_text(
        "const TARGET = 10\n"
        "const CH_A = 'a'\n"
        "fn fib(n: i64) -> i64 {\n"
        "  if n <= 1 { return n }\n"
        "  return fib(n - 1) + fib(n - 2)\n"
        "}\n"
        "acc = fib(TARGET)\n"
        "acc += CH_A - 97\n"
        'print("STAGE 2 OK")\n'
        "exit(acc)\n",
        encoding="utf-8",
    )
    c3 = subprocess.run([str(stratac2), str(prog_src), str(prog_bin)], capture_output=True, text=True, check=False)
    assert c3.returncode == 0, f"Stage 2 compile failed: {c3.stdout} {c3.stderr}"
    run = subprocess.run([str(prog_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 55
    assert run.stdout == "STAGE 2 OK\n"


def test_stage2_stratac_for_not_print_i64_and_native_tests(tmp_path: Path):
    """Stage 2.2 & 2.3: self-hosted stratac1 compiles for-loops, not, print(i64),
    and native test/assert blocks (stripped in prod, executed with --test)."""
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], capture_output=True, text=True, check=False)
    assert c1.returncode == 0, c1.stderr

    src = tmp_path / "stage2_prog.core"
    src.write_text(
        "fn sum_odds(limit: i64) -> i64 {\n"
        "  total = 0\n"
        "  for i in 1..limit {\n"
        "    if (i & 1) == 0 {\n"
        "      continue\n"
        "    }\n"
        "    if not (i > 10) {\n"
        "      total += i\n"
        "    }\n"
        "  }\n"
        "  return total\n"
        "}\n"
        'test "sum_odds up to 11 is 25" {\n'
        "  assert(sum_odds(11) == 25)\n"
        "}\n"
        'test "sum_odds up to 5 is 4" {\n'
        "  assert(sum_odds(5) == 4)\n"
        "}\n"
        "res = sum_odds(11)\n"
        "print(res)\n"
        "exit(res)\n",
        encoding="utf-8",
    )

    # 1) Production build via self-hosted stratac1 strips tests and prints 25
    prod_bin = tmp_path / "stage2_prod"
    cp = subprocess.run([str(stratac1), str(src), str(prod_bin)], capture_output=True, text=True, check=False)
    assert cp.returncode == 0, cp.stderr
    rp = subprocess.run([str(prod_bin)], capture_output=True, text=True, check=False)
    assert rp.returncode == 25
    assert rp.stdout == "25\n"

    # 2) Test build via self-hosted `stratac1 --test` runs native test blocks!
    test_bin = tmp_path / "stage2_test"
    ct = subprocess.run([str(stratac1), "--test", str(src), str(test_bin)], capture_output=True, text=True, check=False)
    assert ct.returncode == 0, ct.stderr
    rt = subprocess.run([str(test_bin)], capture_output=True, text=True, check=False)
    assert rt.returncode == 0
    assert "PASS sum_odds up to 11 is 25" in rt.stdout
    assert "PASS sum_odds up to 5 is 4" in rt.stdout


def test_stage2_stratac_struct_defer_and_mock(tmp_path: Path):
    """Stage 2.4: self-hosted stratac1 compiles struct (SROA), defer (LIFO),
    and with mock inside native --test blocks."""
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], capture_output=True, text=True, check=False)
    assert c1.returncode == 0, c1.stderr

    src = tmp_path / "stage2_full.core"
    src.write_text(
        "struct Point {\n"
        "  x: i64\n"
        "  y: i64\n"
        "}\n"
        "fn get_base() -> i64 { return 10 }\n"
        "fn fake_base() -> i64 { return 100 }\n"
        "fn work() -> i64 {\n"
        '  defer print("second")\n'
        '  defer print("first")\n'
        "  p = Point(10, 27)\n"
        "  p.x += 5\n"
        '  print("body")\n'
        "  return p.x + p.y\n"
        "}\n"
        'test "real base is 10" {\n'
        "  assert(get_base() == 10)\n"
        "}\n"
        'test "mocked base is 100" {\n'
        "  with mock get_base = fake_base {\n"
        "    assert(get_base() == 100)\n"
        "  }\n"
        "}\n"
        "r = work()\n"
        "print(r)\n"
        "exit(r)\n",
        encoding="utf-8",
    )

    # 1) Production build via stratac1: struct + defer LIFO, tests stripped
    prod_bin = tmp_path / "s2_prod"
    cp = subprocess.run([str(stratac1), str(src), str(prod_bin)], capture_output=True, text=True, check=False)
    assert cp.returncode == 0, cp.stderr
    rp = subprocess.run([str(prod_bin)], capture_output=True, text=True, check=False)
    assert rp.returncode == 42
    assert rp.stdout == "body\nfirst\nsecond\n42\n"

    # 2) Test build via `stratac1 --test`: runs native test + with mock
    test_bin = tmp_path / "s2_test"
    ct = subprocess.run([str(stratac1), "--test", str(src), str(test_bin)], capture_output=True, text=True, check=False)
    assert ct.returncode == 0, ct.stderr
    rt = subprocess.run([str(test_bin)], capture_output=True, text=True, check=False)
    assert rt.returncode == 0
    assert "PASS real base is 10" in rt.stdout
    assert "PASS mocked base is 100" in rt.stdout


def test_stage2_stratac_imports_match_and_table_agg(tmp_path: Path):
    """Stage 2.5: self-hosted stratac1 compiles `import std.math`, `match/case`,
    and `table.count` / `table.sum`!"""
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], capture_output=True, text=True, check=False)
    assert c1.returncode == 0, c1.stderr

    src = tmp_path / "s2_mod_match_tbl.core"
    src.write_text(
        "import std.math\n"
        "table sensors[8] {\n"
        "  temp: i64\n"
        "  limit: i64\n"
        "}\n"
        "for i in 0..8 {\n"
        "  sensors.temp[i] = i * 10\n"
        "  sensors.limit[i] = 45\n"
        "}\n"
        "alarms = sensors.count(temp > limit)\n"
        "total = sensors.sum(temp)\n"
        "v = math.abs(-20) + math.max(5, 12)\n"
        "match v {\n"
        "  case 32 {\n"
        '    print("MATCH 32")\n'
        "  }\n"
        "  else {\n"
        '    print("OTHER")\n'
        "  }\n"
        "}\n"
        "print(alarms)\n"
        "print(total)\n"
        "exit(v + alarms)\n",
        encoding="utf-8",
    )

    out_bin = tmp_path / "s2_mod_bin"
    cp = subprocess.run(
        [str(stratac1), str(src), str(out_bin)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    rp = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    # temp: 0,10,20,30,40,50,60,70 -> >45: 50,60,70 (3 alarms); sum = 280; v = 32 -> exit 35
    assert rp.returncode == 35
    assert rp.stdout == "MATCH 32\n3\n280\n"


def test_stage2_stratac_string_slices(tmp_path: Path):
    """Stage 2.6: self-hosted stratac1 compiles first-class []u8 string slices:
    literals, .len, indexing s[i], sub-slicing s[a..b], == / !=, print(s), and fn(s: []u8)."""
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], capture_output=True, text=True, check=False)
    assert c1.returncode == 0, c1.stderr

    src = tmp_path / "s2_slices.core"
    src.write_text(
        "fn count_a(s: []u8) -> i64 {\n"
        "  c = 0\n"
        "  for i in 0..s.len {\n"
        "    if s[i] == 'A' {\n"
        "      c += 1\n"
        "    }\n"
        "  }\n"
        "  return c\n"
        "}\n"
        's = "STRATA"\n'
        't = "STRATA"\n'
        'u = "CORE"\n'
        "print(s)\n"
        "sub = s[1..4]\n"
        "print(sub)\n"
        "eq = 0\n"
        "if s == t {\n"
        "  eq += 10\n"
        "}\n"
        "if s != u {\n"
        "  eq += 1\n"
        "}\n"
        "if s == u {\n"
        "  eq += 100\n"
        "}\n"
        "na = count_a(s)\n"
        "print(na)\n"
        "print(s.len)\n"
        "exit(eq + na + sub.len + (s[0] - 'S'))\n",
        encoding="utf-8",
    )

    out_bin = tmp_path / "s2_slices_bin"
    cp = subprocess.run([str(stratac1), str(src), str(out_bin)], capture_output=True, text=True, check=False)
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    rp = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    # eq = 11, na = 2, sub.len = 3, s[0] - 'S' = 0 -> exit 16
    assert rp.returncode == 16
    assert rp.stdout == "STRATA\nTRA\n2\n6\n"


def test_stage2_stratac_debug_bounds_checks(tmp_path: Path):
    """Stage 2.7: self-hosted stratac1 -g emits runtime bounds checks on buf[i] and tbl.col[i]
    that panic with exit code 101 and 'PANIC: index out of bounds' on stderr."""
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], capture_output=True, text=True, check=False)
    assert c1.returncode == 0, c1.stderr

    # 1) Valid in-bounds accesses under -g succeed normally
    ok_src = tmp_path / "ok_dbg.core"
    ok_src.write_text(
        "buf b[8]\n"
        "table t[4] {\n"
        "  x: i64\n"
        "}\n"
        "b[7] = 99\n"
        "t.x[3] = 7\n"
        "exit(b[7] + t.x[3])\n",
        encoding="utf-8",
    )
    ok_bin = tmp_path / "ok_dbg_bin"
    c_ok = subprocess.run([str(stratac1), "-g", str(ok_src), str(ok_bin)], capture_output=True, text=True, check=False)
    assert c_ok.returncode == 0, c_ok.stderr
    r_ok = subprocess.run([str(ok_bin)], capture_output=True, text=True, check=False)
    assert r_ok.returncode == 106

    # 2) Out-of-bounds buf access panics with exit 101
    oob_buf_src = tmp_path / "oob_buf.core"
    oob_buf_src.write_text(
        "buf b[8]\n"
        "idx = 10\n"
        "b[idx] = 1\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    oob_buf_bin = tmp_path / "oob_buf_bin"
    c_b = subprocess.run([str(stratac1), "-g", str(oob_buf_src), str(oob_buf_bin)], capture_output=True, text=True, check=False)
    assert c_b.returncode == 0, c_b.stderr
    r_b = subprocess.run([str(oob_buf_bin)], capture_output=True, text=True, check=False)
    assert r_b.returncode == 101
    assert "PANIC: index out of bounds" in r_b.stderr

    # 3) Out-of-bounds table access panics with exit 101
    oob_tbl_src = tmp_path / "oob_tbl.core"
    oob_tbl_src.write_text(
        "table t[4] {\n"
        "  x: i64\n"
        "}\n"
        "idx = 5\n"
        "t.x[idx] = 42\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    oob_tbl_bin = tmp_path / "oob_tbl_bin"
    c_t = subprocess.run([str(stratac1), "-g", str(oob_tbl_src), str(oob_tbl_bin)], capture_output=True, text=True, check=False)
    assert c_t.returncode == 0, c_t.stderr
    r_t = subprocess.run([str(oob_tbl_bin)], capture_output=True, text=True, check=False)
    assert r_t.returncode == 101
    assert "PANIC: index out of bounds" in r_t.stderr


def test_stage2_stratac_print_interp_and_xray(tmp_path: Path):
    """Stage 2.8: self-hosted stratac1 compiles print("a={x} s={name}") interpolation
    and emits a native --xray report (SoA tables, AVX2 SIMD loops, W^X ELF64 sizes)."""
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], capture_output=True, text=True, check=False)
    assert c1.returncode == 0, c1.stderr

    src = tmp_path / "s2_interp_xray.core"
    src.write_text(
        "table sensors[16] {\n"
        "  temp: i64\n"
        "  limit: i64\n"
        "}\n"
        "for i in 0..16 {\n"
        "  sensors.temp[i] = i * 10\n"
        "  sensors.limit[i] = 100\n"
        "}\n"
        'tag = "STRATA"\n'
        "alarms = sensors.count(temp > limit)\n"
        "total = sensors.sum(temp)\n"
        'print("sys={tag} alarms={alarms} total={total}")\n'
        "exit(alarms)\n",
        encoding="utf-8",
    )

    out_bin = tmp_path / "s2_ix_bin"
    cp = subprocess.run([str(stratac1), "--xray", str(src), str(out_bin)], capture_output=True, text=True, check=False)
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"
    assert "STRATA X-RAY" in cp.stdout
    assert "AVX2 SIMD loops:" in cp.stdout
    assert "W^X ELF64" in cp.stdout

    rp = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    # temps 110,120,130,140,150 > 100 -> 5 alarms; sum = 0+10+...+150 = 1200
    assert rp.returncode == 5
    assert rp.stdout == "sys=STRATA alarms=5 total=1200\n"


def test_stage2_stratac_compiles_native_strata_exec_and_strata_pack_zero_python(tmp_path: Path):
    """Stage 2.9: pure STRATA Stage 2 compiler (`stratac1`) compiles `tools/strata_exec.core`
    and `tools/strata_pack.core` with ZERO Python, and the resulting binaries inspect,
    execute (via memfd_create+execveat), sign, and verify SUEF v1 universal executables."""
    import json
    from strata.pipeline import compile_to_elf64

    root = STRATAC_SRC.parents[1]
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], cwd=root, capture_output=True, text=True)
    assert c1.returncode == 0, c1.stderr

    pure_exec = tmp_path / "strata_exec_pure"
    pure_pack = tmp_path / "strata_pack_pure"
    ce = subprocess.run([str(stratac1), str(root / "tools/strata_exec.core"), str(pure_exec)], cwd=root, capture_output=True, text=True)
    assert ce.returncode == 0, ce.stderr
    cp = subprocess.run([str(stratac1), str(root / "tools/strata_pack.core"), str(pure_pack)], cwd=root, capture_output=True, text=True)
    assert cp.returncode == 0, cp.stderr

    # Build a SUEF v1 universal binary to test end-to-end
    univ = tmp_path / "hello_univ.exe"
    univ.write_bytes(compile_to_elf64('print("PURE STRATA TOOLCHAIN OK")\nexit(0)\n', filename="h.core", target="universal-x86_64"))

    # 1. Inspect via pure-STRATA-compiled strata_exec
    insp = subprocess.run([str(pure_exec), "--inspect", str(univ)], capture_output=True, text=True)
    assert insp.returncode == 0, insp.stderr + insp.stdout
    idata = json.loads(insp.stdout)
    assert idata["ok"] is True
    assert len(idata["slices"]) == 2
    assert all(sl["sha256_ok"] for sl in idata["slices"])

    # 2. Execute in RAM via pure-STRATA-compiled strata_exec
    ex = subprocess.run([str(pure_exec), str(univ)], capture_output=True, text=True)
    assert ex.returncode == 0, ex.stderr + ex.stdout
    assert "PURE STRATA TOOLCHAIN OK" in ex.stdout

    # 3. Sign & verify via pure-STRATA-compiled strata_pack
    sg = subprocess.run([str(pure_pack), "sign", str(univ), "stage2-key"], capture_output=True, text=True)
    assert sg.returncode == 0, sg.stderr + sg.stdout
    assert json.loads(sg.stdout)["ok"] is True

    vs = subprocess.run([str(pure_pack), "verify-sig", str(univ), "stage2-key"], capture_output=True, text=True)
    assert vs.returncode == 0, vs.stderr + vs.stdout
    assert json.loads(vs.stdout)["ok"] is True


def test_stage2_stratac_builds_wx_windows_pe64_and_pure_suef_universal_zero_python(tmp_path: Path):
    """Stage 2.10: 100% zero-Python universal Windows+Linux build pipeline:
    stratac1 (--target windows-x86_64 + linux-x86_64) -> strata_pack_pure -> strata_exec_pure."""
    import json
    import struct
    from strata.backend.pe64 import STRATA_UNIVERSAL_MAGIC
    from strata.backend.suef import parse_suef

    root = STRATAC_SRC.parents[1]
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    assert subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], cwd=root, check=False).returncode == 0

    pure_exec = tmp_path / "strata_exec_pure"
    pure_pack = tmp_path / "strata_pack_pure"
    assert subprocess.run([str(stratac1), str(root / "tools/strata_exec.core"), str(pure_exec)], cwd=root, check=False).returncode == 0
    assert subprocess.run([str(stratac1), str(root / "tools/strata_pack.core"), str(pure_pack)], cwd=root, check=False).returncode == 0

    app_src = tmp_path / "app.core"
    app_src.write_text(
        'buf scratch[16]\n'
        'scratch[0] = 42\n'
        'print("ZERO PYTHON UNIVERSAL!")\n'
        'print(scratch[0])\n'
        'exit(0)\n',
        encoding="utf-8",
    )

    win_exe = tmp_path / "app_win.exe"
    lin_bin = tmp_path / "app_lin"
    univ_exe = tmp_path / "app_univ.exe"

    # 1. Compile Windows PE32+ and Linux ELF64 with pure STRATA Stage 2 compiler
    cw = subprocess.run([str(stratac1), "--target", "windows-x86_64", str(app_src), str(win_exe)], capture_output=True, text=True)
    assert cw.returncode == 0, cw.stderr + cw.stdout
    cl = subprocess.run([str(stratac1), str(app_src), str(lin_bin)], capture_output=True, text=True)
    assert cl.returncode == 0, cl.stderr + cl.stdout

    # 2. Strictly validate PE32+ headers & W^X section characteristics
    pe = win_exe.read_bytes()
    assert pe[0:2] == b"MZ"
    assert struct.unpack_from("<I", pe, 0x3C)[0] == 0x50
    assert pe[0x40:0x48] == STRATA_UNIVERSAL_MAGIC
    assert pe[0x50:0x54] == b"PE\x00\x00"
    machine, nsects = struct.unpack_from("<HH", pe, 0x54)
    assert machine == 0x8664
    assert nsects == 3
    opt_magic = struct.unpack_from("<H", pe, 0x68)[0]
    assert opt_magic == 0x020B
    # Verify all 3 sections are strictly W^X (no section has both WRITE 0x80000000 and EXECUTE 0x20000000)
    sec_base = 0x54 + 20 + 240
    for si in range(nsects):
        chars = struct.unpack_from("<I", pe, sec_base + si * 40 + 36)[0]
        assert not ((chars & 0x80000000) and (chars & 0x20000000)), f"Section {si} violates W^X: {hex(chars)}"
    assert b"KERNEL32.dll\x00" in pe
    assert b"ExitProcess\x00" in pe
    assert b"WriteFile\x00" in pe
    assert b"VirtualAlloc\x00" in pe

    # 3. Pack into 1-file SUEF v1 universal binary via pure STRATA strata-pack
    pk = subprocess.run([str(pure_pack), "pack", str(win_exe), str(lin_bin), str(univ_exe)], capture_output=True, text=True)
    assert pk.returncode == 0, pk.stderr + pk.stdout
    assert json.loads(pk.stdout)["ok"] is True

    # 4. Verify with Python parse_suef AND execute with pure STRATA strata-exec!
    slices = parse_suef(univ_exe.read_bytes())
    assert [s.target for s in slices] == ["windows-x86_64", "linux-x86_64"]

    ex = subprocess.run([str(pure_exec), str(univ_exe)], capture_output=True, text=True)
    assert ex.returncode == 0, ex.stderr + ex.stdout
    assert ex.stdout.strip().splitlines() == ["ZERO PYTHON UNIVERSAL!", "42"]


def test_stage2_stratac_compiles_and_runs_ipc_demo_multiprocess_and_multithread_zero_python(tmp_path: Path):
    """Stage 2.11 (Krok 2C): pure STRATA Stage 2 compiler compiles `examples/ipc_demo.core`
    (std.ipc + std.process + std.time + std.atomic + OS threads + fork/wait) with ZERO Python."""
    root = STRATAC_SRC.parents[1]
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    assert subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], cwd=root, check=False).returncode == 0

    ipc_bin = tmp_path / "ipc_pure"
    c_run = subprocess.run([str(stratac1), str(root / "examples/ipc_demo.core"), str(ipc_bin)], cwd=root, capture_output=True, text=True)
    assert c_run.returncode == 0, c_run.stderr + c_run.stdout
    r_run = subprocess.run([str(ipc_bin)], capture_output=True, text=True)
    assert r_run.returncode == 0, r_run.stderr + r_run.stdout
    assert "STRATA IPC Ring Buffer OK: sent=2000 sum=2001000" in r_run.stdout

    ipc_test = tmp_path / "ipc_pure_test"
    c_tst = subprocess.run([str(stratac1), "--test", str(root / "examples/ipc_demo.core"), str(ipc_test)], cwd=root, capture_output=True, text=True)
    assert c_tst.returncode == 0, c_tst.stderr + c_tst.stdout
    r_tst = subprocess.run([str(ipc_test)], capture_output=True, text=True)
    assert r_tst.returncode == 0, r_tst.stderr + r_tst.stdout
    assert "PASS Two OS processes exchange 5,000 messages" in r_tst.stdout
    assert "PASS Two OS threads exchange 2,000 messages" in r_tst.stdout
    assert "PASS IPC safety guards" in r_tst.stdout


def test_stage2_stratac_enum_result_try_propagation_and_json_protocol(tmp_path: Path):
    """Stage 2.12 (Krok 2D): pure STRATA Stage 2 compiler supports enum, zero-cost
    Result<T, E> dual-register (rax, rdx) ABI with Ok/Err/? propagation, and --json."""
    import json

    root = STRATAC_SRC.parents[1]
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    assert subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], cwd=root, check=False).returncode == 0

    src = tmp_path / "res_enum.core"
    src.write_text(
        "enum ErrCode {\n"
        "    DivZero = 10,\n"
        "    Neg = 20\n"
        "}\n"
        "fn safe_div(a: i64, b: i64) -> Result<i64, i64> {\n"
        "    if b == 0 {\n"
        "        return Err(ErrCode.DivZero)\n"
        "    }\n"
        "    return Ok(a / b)\n"
        "}\n"
        "fn compute(x: i64, y: i64) -> Result<i64, i64> {\n"
        "    q = safe_div(x, y)?\n"
        "    return Ok(q * 2)\n"
        "}\n"
        "print(unwrap(compute(21, 1)))\n"
        "print(is_ok(compute(21, 1)))\n"
        "print(is_err(compute(21, 0)))\n"
        "print(unwrap(compute(21, 0)))\n"
        "exit(0)\n",
        encoding="utf-8",
    )

    out_bin = tmp_path / "res_enum_bin"
    cp = subprocess.run([str(stratac1), "--json", str(src), str(out_bin)], capture_output=True, text=True)
    assert cp.returncode == 0, cp.stderr + cp.stdout
    meta = json.loads(cp.stdout)
    assert meta["schema_version"] == "1.0"
    assert meta["ok"] is True
    assert meta["command"] == "build"
    assert meta["compiler"] == "stratac-stage2"
    assert meta["functions"] == 2
    assert meta["bytes"] > 0

    rp = subprocess.run([str(out_bin)], capture_output=True, text=True)
    assert rp.returncode == 0, rp.stderr + rp.stdout
    assert rp.stdout.strip().splitlines() == ["42", "1", "1", "10"]



