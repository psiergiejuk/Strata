from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from strata.backend import suef, x86_64
from strata.frontend.lexer import tokenize
from strata.ir.span import ContractError, LayerBoundaryError, LexError
from strata.passes.optimizer import _fold_binop
from strata.pipeline import compile_all_layers, compile_to_elf64

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


# --- P0: Correctness & Safety ---


def test_p0_defer_runs_on_early_return_in_if_loop_match(run_elf):
    src = (
        "fn f(flag: i64) -> i64 {\n"
        '    defer print("DEFER_RAN")\n'
        "    if flag == 1 {\n"
        "        return 1\n"
        "    }\n"
        "    i = 0\n"
        "    loop i < 3 {\n"
        "        if flag == 2 {\n"
        "            return 2\n"
        "        }\n"
        "        i = i + 1\n"
        "    }\n"
        "    return 0\n"
        "}\n"
        "print(f(1))\n"
        "print(f(2))\n"
        "print(f(0))\n"
        "exit(0)\n"
    )
    proc = run_elf(compile_to_elf64(src, filename="p0_defer.core"), name="p0_defer")
    assert proc.returncode == 0
    assert proc.stdout.decode("utf-8") == "DEFER_RAN\n1\nDEFER_RAN\n2\nDEFER_RAN\n0\n"


def test_p0_optimize_core1_preserves_user_core1_fn_r8(run_elf):
    src = (
        "@arch(x86_64)\n"
        "core1 fn test_r8(x: i64) -> i64 clobbers(rax, r8) {\n"
        "    r8 = rdi\n"
        "    rax += r8\n"
        "    rax = r8\n"
        "    ret\n"
        "}\n"
        "print(test_r8(42))\n"
        "exit(0)\n"
    )
    proc = run_elf(compile_to_elf64(src, filename="p0_core1.core"), name="p0_core1")
    assert proc.returncode == 0
    assert proc.stdout.decode("utf-8").strip() == "42"


def test_p0_x86_64_encoder_edge_cases():
    # SIB byte 0x24 for rsp/r12 and mod=01 disp8=0 for rbp/r13
    assert x86_64.encode_store_byte("rsp", "rax") == bytes([0x88, 0x04, 0x24])
    assert x86_64.encode_store_byte("r12", "rax") == bytes([0x41, 0x88, 0x04, 0x24])
    assert x86_64.encode_store_byte("rbp", "rax") == bytes([0x88, 0x45, 0x00])
    assert x86_64.encode_store_byte("r13", "rax") == bytes([0x41, 0x88, 0x45, 0x00])

    assert x86_64.encode_avx2_load_ymm(1, "rsp") == bytes([0xC4, 0xE1, 0x7E, 0x6F, 0x0C, 0x24])
    assert x86_64.encode_avx2_load_ymm(1, "rbp") == bytes([0xC4, 0xE1, 0x7E, 0x6F, 0x4D, 0x00])

    with pytest.raises(ValueError):
        x86_64.encode_store_rsp_zero(128)
    with pytest.raises(ValueError):
        x86_64.encode_call_rip_rel32(1 << 32)


def test_p0_fold_binop_exact_i64_division():
    big = (1 << 60) + 1
    assert _fold_binop("/", big, 1) == big
    assert _fold_binop("/", -big, 1) == -big
    assert _fold_binop("/", -7, 2) == -3


# --- P1: Contracts & Trust Boundaries ---


def test_p1_transitive_no_alloc_and_core1_atomic_effects():
    src_alloc = (
        "fn helper() -> i64 {\n"
        "    buf b[16]\n"
        "    return 7\n"
        "}\n"
        "@no_alloc\n"
        "fn caller() -> i64 {\n"
        "    return helper()\n"
        "}\n"
        "exit(caller())\n"
    )
    with pytest.raises(ContractError, match="@no_alloc"):
        compile_all_layers(src_alloc, filename="p1_alloc.core")

    src_syscall = (
        "import std.os\n"
        "@no_syscall\n"
        "fn bad() -> i64 {\n"
        "    return os.getpid()\n"
        "}\n"
        "exit(bad())\n"
    )
    with pytest.raises(ContractError, match="@no_syscall"):
        compile_all_layers(src_syscall, filename="p1_sys.core", base_dir=REPO_ROOT)

    src_atomic = (
        "import std.atomic\n"
        "buf b[16]\n"
        "@pure\n"
        "fn bad_pure(p: i64) -> i64 {\n"
        "    atomic.store(p, 1)\n"
        "    return 1\n"
        "}\n"
        "exit(0)\n"
    )
    with pytest.raises(ContractError, match="@pure"):
        compile_all_layers(src_atomic, filename="p1_atomic.core", base_dir=REPO_ROOT)


def test_p1_must_close_rejects_is_closed_and_conditional_and_overwrite():
    src_is_closed = (
        "import std.ipc\n"
        "fn leak() -> i64 {\n"
        "    r = ipc.create(16)\n"
        "    c = ipc.is_closed(r)\n"
        "    return c\n"
        "}\n"
        "exit(0)\n"
    )
    with pytest.raises(ContractError, match="@must_close"):
        compile_all_layers(src_is_closed, filename="p1_mc1.core", base_dir=REPO_ROOT)

    src_cond = (
        "import std.ipc\n"
        "fn leak_cond(flag: i64) -> i64 {\n"
        "    r = ipc.create(16)\n"
        "    if flag == 1 {\n"
        "        ipc.destroy(r)\n"
        "    }\n"
        "    return 0\n"
        "}\n"
        "exit(0)\n"
    )
    with pytest.raises(ContractError, match="@must_close"):
        compile_all_layers(src_cond, filename="p1_mc2.core", base_dir=REPO_ROOT)

    src_overwrite = (
        "import std.ipc\n"
        "fn leak_ow() -> i64 {\n"
        "    r = ipc.create(16)\n"
        "    r = ipc.create(16)\n"
        "    ipc.destroy(r)\n"
        "    return 0\n"
        "}\n"
        "exit(0)\n"
    )
    with pytest.raises(ContractError, match="overwritten"):
        compile_all_layers(src_overwrite, filename="p1_mc3.core", base_dir=REPO_ROOT)


def test_p1_validate_clobbers_requires_rcx_r11_on_syscall():
    src = (
        "@arch(x86_64)\n"
        "core1 fn bad_sys() -> i64 clobbers(rax) {\n"
        "    rax = 39\n"
        "    syscall\n"
        "    ret\n"
        "}\n"
        "exit(bad_sys())\n"
    )
    with pytest.raises(LayerBoundaryError, match="clobbers"):
        compile_all_layers(src, filename="p1_clobber.core")


def test_p1_suef_wx_verified_requires_real_headers():
    fake_pe = b"MZ" + b"\x00" * 0x3E + suef.STRATA_UNIVERSAL_MAGIC + b"NOT_A_REAL_PE"
    fake_elf = b"NOT_AN_ELF_AT_ALL"
    packed = suef.pack_suef(fake_pe, {"linux-x86_64": fake_elf})
    slices = suef.parse_suef(packed)
    assert all(not sl.to_dict()["wx_verified"] for sl in slices)


# --- P2: Stdlib & Native Tools ---


def test_p2_std_crypto_datetime_json_fixes(run_elf):
    src = (
        "import std.crypto\n"
        "import std.datetime\n"
        "import std.json\n"
        'assert_fnv = crypto.fnv1a_64("foobar")\n'
        "print(assert_fnv)\n"
        "print(datetime.year(-1))\n"
        "print(datetime.month(-1))\n"
        "print(datetime.day(-1))\n"
        "print(datetime.hour(-1))\n"
        "print(datetime.minute(-1))\n"
        "print(datetime.second(-1))\n"
        "print(datetime.days_in_month(2026, 0))\n"
        "print(datetime.days_in_month(2026, 13))\n"
        'doc = "{\\"meta\\":{\\"id\\":99},\\"id\\":1}"\n'
        'print(json.get_int(doc, "id"))\n'
        "exit(0)\n"
    )
    proc = run_elf(compile_to_elf64(src, filename="p2_std.core", base_dir=REPO_ROOT), name="p2_std")
    assert proc.returncode == 0
    lines = proc.stdout.decode("utf-8").strip().splitlines()
    assert lines == [
        "-8821353812377114648",
        "1969",
        "12",
        "31",
        "23",
        "59",
        "59",
        "0",
        "0",
        "1",
    ]


# --- P3: CLI JSON, Features & Lexer ---


def test_p3_cli_json_errors_and_features_and_lexer():
    for cmd_args in (
        ("check", "--json", "/nonexistent_strata_file.core"),
        ("inspect", "--json", "/nonexistent_strata_bin.exe"),
        ("sign", "--json", "/nonexistent_strata_bin"),
    ):
        cp = _run_cli(*cmd_args)
        assert cp.returncode == 1
        data = json.loads(cp.stdout)
        assert data["schema_version"] == "1.0"
        assert data["ok"] is False

    cp_feat = _run_cli("features")
    assert cp_feat.returncode == 0
    feat = json.loads(cp_feat.stdout)
    assert feat["schema_version"] == "1.0"
    assert "clean" in feat["commands"]

    # Lexer: reject bare 0x, accept decimal underscores
    with pytest.raises(LexError):
        tokenize("x = 0x\n", filename="bad_hex.core")
    toks = tokenize("x = 1_000_000\n", filename="dec_sep.core")
    assert any(t.kind == "INT" and t.value == "1000000" for t in toks)


# --- v0.6.2: Real-world sdup dogfooding fixes ---


def test_v062_standalone_try_expr_and_option_check_json(run_elf, tmp_path: Path):
    src = (
        "enum AppErr { Bad }\n"
        "fn step(x: i64) -> Result<i64, AppErr> {\n"
        "    if x < 0 { return Err(AppErr.Bad) }\n"
        "    return Ok(x + 1)\n"
        "}\n"
        "fn find_opt(x: i64) -> Option<i64> {\n"
        "    if x > 0 { return Some(x) }\n"
        "    return None\n"
        "}\n"
        "fn run_flow(x: i64) -> Result<i64, AppErr> {\n"
        '    defer print("CLEANUP")\n'
        "    step(x)?\n"
        "    return Ok(42)\n"
        "}\n"
        "out = 0\n"
        "match run_flow(-1) {\n"
        "    Ok(v) { out = v }\n"
        "    Err(e) { out = 99 }\n"
        "}\n"
        "print(out)\n"
        "match run_flow(5) {\n"
        "    Ok(v) { out = v }\n"
        "    Err(e) { out = 88 }\n"
        "}\n"
        "print(out)\n"
        "exit(0)\n"
    )
    proc = run_elf(compile_to_elf64(src, filename="v062_try.core"), name="v062_try")
    assert proc.returncode == 0
    assert proc.stdout.decode("utf-8") == "CLEANUP\n99\nCLEANUP\n42\n"

    src_file = tmp_path / "v062_opt.core"
    src_file.write_text(src, encoding="utf-8")
    cp = _run_cli("check", "--json", str(src_file))
    assert cp.returncode == 0, cp.stdout + cp.stderr
    data = json.loads(cp.stdout)
    assert "find_opt" in data["option_functions"]
    assert "find_opt" not in data["result_functions"]
    assert "step" in data["result_functions"]
    assert "run_flow" in data["result_functions"]


def test_v062_windows_getcommandlinea_and_syswritebuf_stdout(tmp_path: Path):
    import shutil

    src = tmp_path / "win_argv_buf.core"
    src.write_text(
        "buf msg[16]\n"
        "msg[0] = 79\n"  # O
        "msg[1] = 75\n"  # K
        "msg[2] = 10\n"  # \n
        "file_write_buf(1, msg, 3)\n"
        "print(os.argc())\n"
        "if os.argc() >= 3 {\n"
        "    a1 = os.argv(1)\n"
        "    a2 = os.argv(2)\n"
        "    print(a1)\n"
        "    print(a2)\n"
        "}\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "win_argv_buf.exe"
    cp = _run_cli("build", "--target", "windows-x86_64", str(src), "-o", str(exe))
    assert cp.returncode == 0, cp.stdout + cp.stderr
    assert exe.exists()

    wine = shutil.which("wine64") or shutil.which("wine")
    if wine:
        wine_pfx = tmp_path / "wine_pfx"
        env = dict(os.environ)
        env["WINEPREFIX"] = str(wine_pfx)
        env["WINEDEBUG"] = "-all"
        env["WINEDLLOVERRIDES"] = "mscoree,mshtml="
        out_f = tmp_path / "out.txt"
        err_f = tmp_path / "err.txt"
        try:
            with out_f.open("w", encoding="utf-8") as fo, err_f.open("w", encoding="utf-8") as fe:
                rp = subprocess.run(
                    [wine, str(exe), "alpha", "hello world"],
                    env=env,
                    stdout=fo,
                    stderr=fe,
                    check=False,
                    timeout=30,
                )
            assert rp.returncode == 0, err_f.read_text(encoding="utf-8", errors="replace")
            lines = [ln.strip() for ln in out_f.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
            assert lines == ["OK", "3", "alpha", "hello world"]
        finally:
            shutil.rmtree(wine_pfx, ignore_errors=True)


def test_table_count_scalar_rhs_avx2_and_tail(run_elf):
    # 19 rows = 4 AVX2 iterations (16 rows) + 3 scalar tail rows!
    src = (
        "table files[19] {\n"
        "    read_ok: i64\n"
        "    delta: i64\n"
        "}\n"
        "i = 0\n"
        "loop i < 19 {\n"
        "    files.read_ok[i] = i & 1\n"
        "    files.delta[i] = i - 10\n"
        "    i = i + 1\n"
        "}\n"
        "c_eq = files.count(read_ok == 1)\n"
        "c_gt = files.count(delta > 2)\n"
        "c_lt = files.count(delta < -5)\n"
        "print(c_eq)\n"
        "print(c_gt)\n"
        "print(c_lt)\n"
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="table_count_const.core")
    simd_diags = layers["core1"].get("simd_diagnostics", [])
    assert len(simd_diags) == 3
    assert all(d["vectorized"] for d in simd_diags)
    assert any(i["node"] == "Avx2BroadcastYmm2" for i in layers["core1"]["instructions"])

    proc = run_elf(compile_to_elf64(src, filename="table_count_const.core"), name="table_count_const")
    assert proc.returncode == 0
    # i in 0..18:
    # read_ok == 1: odd i = 1,3,5,7,9,11,13,15,17 -> 9
    # delta > 2: i - 10 > 2 => i >= 13 (13..18) -> 6
    # delta < -5: i - 10 < -5 => i <= 4 (0..4) -> 5
    assert proc.stdout.decode("utf-8").strip().splitlines() == ["9", "6", "5"]


