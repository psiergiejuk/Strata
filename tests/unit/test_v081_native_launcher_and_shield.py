"""Tests for native zero-Python `build/strata` launcher, `build/strata-doc`,
Stage 2 `--protect` (STRATA Shield v1) + multi-flag CLI, 8192 B REPL lines,
and XMM/YMM clobber validation in `strata.ir.validator`.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from strata.frontend.docs import render_markdown
from strata.frontend.parser import parse
from strata.ir.validator import IRValidationError, LayerBoundaryError, validate_clobbers, validate_ir

REPO_ROOT = Path(__file__).resolve().parents[2]


def _need_bootstrapped() -> None:
    for name in ("strata", "stratac", "strata-exec", "strata-pack", "strata-doc"):
        if not (REPO_ROOT / "build" / name).is_file():
            pytest.skip("requires 'make bootstrap'")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 native toolchain")
def test_native_doc_matches_python_exact(tmp_path: Path) -> None:
    _need_bootstrapped()
    sample = tmp_path / "sample.core"
    src = """//! Module summary line 1
//! Module summary line 2

/// Adds two integers.
/// Returns a + b.
@pure
@no_alloc
fn add(a: i64, b: i64) -> i64 {
    return a + b
}

/// Global counter table.
table hits[64] {
    n: i64
}

/// Answer constant.
const ANSWER: i64 = 42
"""
    sample.write_text(src, encoding="utf-8")
    expected = render_markdown(src, sample.name)
    res = subprocess.run([str(REPO_ROOT / "build" / "strata"), "doc", str(sample)], capture_output=True, text=True, check=True)
    assert res.stdout == expected


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 native toolchain")
def test_native_strata_launcher_end_to_end(tmp_path: Path) -> None:
    _need_bootstrapped()
    launcher = str(REPO_ROOT / "build" / "strata")

    # 1) new + run --native + test --native + clean (zero Python!)
    proj = tmp_path / "demo_proj"
    r_new = subprocess.run([launcher, "new", str(proj)], capture_output=True, text=True, check=True)
    assert (proj / "main.core").is_file()
    assert (proj / "strata.toml").is_file()
    assert (proj / "README.md").is_file()
    assert "Created new STRATA project" in r_new.stdout

    r_run = subprocess.run([launcher, "run", "--native", str(proj / "main.core")], capture_output=True, text=True, check=True)
    assert "Hello from demo_proj!" in r_run.stdout

    r_test = subprocess.run([launcher, "test", "--native", str(proj / "main.core")], capture_output=True, text=True, check=True)
    assert "PASS add works" in r_test.stdout

    # build --native via strata.toml defaults + clean
    (proj / "build").mkdir()
    (proj / "build" / "dummy").write_text("x", encoding="utf-8")
    r_clean = subprocess.run([launcher, "clean"], cwd=str(proj), capture_output=True, text=True, check=True)
    assert not (proj / "build").exists()
    assert "Cleaned" in r_clean.stdout

    # 2) build --native --target universal-x86_64 -> inspect --json -> exec -> sign --json -> verify-sig --json
    univ = tmp_path / "demo_univ.exe"
    r_bu = subprocess.run(
        [launcher, "build", "--native", "--target", "universal-x86_64", str(proj / "main.core"), "-o", str(univ)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert univ.exists()

    r_insp = subprocess.run([launcher, "inspect", "--json", str(univ)], capture_output=True, text=True, check=True)
    idata = json.loads(r_insp.stdout)
    assert idata["ok"] is True and idata["command"] == "inspect" and len(idata["slices"]) == 2

    r_ex = subprocess.run([launcher, "exec", str(univ)], capture_output=True, text=True, check=True)
    assert "Hello from demo_proj!" in r_ex.stdout

    r_sg = subprocess.run([launcher, "sign", "--json", str(univ), "--key", "k9"], capture_output=True, text=True, check=True)
    assert json.loads(r_sg.stdout)["ok"] is True

    r_vs_ok = subprocess.run([launcher, "verify-sig", "--json", str(univ), "--key", "k9"], capture_output=True, text=True, check=True)
    assert json.loads(r_vs_ok.stdout)["ok"] is True

    r_vs_bad = subprocess.run([launcher, "verify-sig", "--json", str(univ), "--key", "wrong"], capture_output=True, text=True, check=False)
    assert r_vs_bad.returncode != 0
    assert json.loads(r_vs_bad.stdout)["ok"] is False

    # 3) build --native --target all
    both = tmp_path / "both_out"
    subprocess.run(
        [launcher, "build", "--native", "--target", "all", str(proj / "main.core"), "-o", str(both)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert both.exists() and both.with_suffix(".exe").exists()

    # 4) Seamless Python fallback for commands not yet native
    r_feat = subprocess.run([launcher, "features"], capture_output=True, text=True, check=True)
    assert json.loads(r_feat.stdout)["version"] == "0.8.0"

    # 5) ./strata POSIX wrapper delegates cleanly
    r_wrap = subprocess.run([str(REPO_ROOT / "strata"), "doc", str(proj / "main.core")], capture_output=True, text=True, check=True)
    assert r_wrap.stdout.startswith("# `main.core`")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 Stage 2")
def test_stage2_protect_wx_and_multiflag_cli(tmp_path: Path) -> None:
    _need_bootstrapped()
    stratac = str(REPO_ROOT / "build" / "stratac")
    src = tmp_path / "secret.core"
    src.write_text(
        """
k = 77
print("TOP_SECRET_SHIELD_9876")
print("VAL_PREFIX_ZZ={k}")
""",
        encoding="utf-8",
    )
    out_elf = tmp_path / "secret_elf"
    out_pe = tmp_path / "secret_pe.exe"

    # Multi-flag CLI: --protect --json (Linux) and --windows --protect --json (PE32+)
    rl = subprocess.run([stratac, "--protect", "--json", str(src), str(out_elf)], capture_output=True, text=True, check=True)
    assert json.loads(rl.stdout)["ok"] is True

    rw = subprocess.run([stratac, "--windows", "--protect", "--json", str(src), str(out_pe)], capture_output=True, text=True, check=True)
    assert json.loads(rw.stdout)["ok"] is True
    assert out_pe.read_bytes()[:2] == b"MZ"

    # Plaintext secrets MUST NOT appear in binary while runtime prints them faithfully
    raw = out_elf.read_bytes()
    assert b"TOP_SECRET_SHIELD_9876" not in raw
    assert b"VAL_PREFIX_ZZ=" not in raw

    # Verify strict W^X ELF64 (zero PT_LOAD with PF_W | PF_X)
    e_phoff = struct.unpack_from("<Q", raw, 32)[0]
    e_phentsize = struct.unpack_from("<H", raw, 54)[0]
    e_phnum = struct.unpack_from("<H", raw, 56)[0]
    for idx in range(e_phnum):
        p_type, p_flags = struct.unpack_from("<II", raw, e_phoff + idx * e_phentsize)
        if p_type == 1:
            assert (p_flags & 3) != 3

    rr = subprocess.run([str(out_elf)], capture_output=True, text=True, check=True)
    assert rr.stdout == "TOP_SECRET_SHIELD_9876\nVAL_PREFIX_ZZ=77\n"

    # Also test via strata build --native --protect
    out_cli = tmp_path / "secret_cli"
    subprocess.run(
        [str(REPO_ROOT / "build" / "strata"), "build", "--native", "--protect", str(src), "-o", str(out_cli)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert b"TOP_SECRET_SHIELD_9876" not in out_cli.read_bytes()
    assert subprocess.run([str(out_cli)], capture_output=True, text=True, check=True).stdout == rr.stdout


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 Stage 2 REPL")
def test_stage2_repl_accepts_line_over_1000_bytes() -> None:
    _need_bootstrapped()
    # 600 terms of "1+" + "1" = 1201 bytes -> evaluates to 601
    expr = "+".join(["1"] * 601)
    assert len(expr) > 1000
    proc = subprocess.run(
        [str(REPO_ROOT / "build" / "stratac"), "--repl"],
        input=f"{expr}\nexit\n",
        capture_output=True,
        text=True,
        check=True,
    )
    assert "=> 601" in proc.stdout


def test_validator_checks_xmm_and_ymm_clobbers() -> None:
    # Parser allows xmm/ymm registers in clobbers(...)
    parsed = parse("@arch(x86_64)\ncore1 fn simd_stub() -> i64 clobbers(rax, xmm0, ymm1) {\n  rax = 0\n  ret\n}\n")
    assert parsed["functions"][0]["clobbers"] == ["rax", "xmm0", "ymm1"]

    def _fn(clobbers: list[str], insts: list[dict]) -> dict:
        return {"node": "Core1FnDef", "layer": "core1", "name": "f", "clobbers": clobbers, "instructions": insts}

    cases = [
        ({"node": "MovToXmm", "layer": "core1", "xmm": 3, "src": "rax"}, "xmm3"),
        ({"node": "Avx2ZeroYmm0", "layer": "core1"}, "ymm0"),
        ({"node": "Avx2LoadYmm", "layer": "core1", "ymm": 1, "addr": "rdi"}, "ymm1"),
        ({"node": "Avx2BroadcastYmm2", "layer": "core1"}, "ymm2"),
        ({"node": "Avx2CmpYmm", "layer": "core1", "op": ">"}, "ymm1"),
        ({"node": "Avx2AddYmm0", "layer": "core1"}, "ymm0"),
        ({"node": "Avx2SubYmm0", "layer": "core1"}, "ymm0"),
    ]
    for inst, expected_reg in cases:
        with pytest.raises(LayerBoundaryError, match=expected_reg):
            validate_clobbers(_fn([], [inst]))
        validate_clobbers(_fn([expected_reg], [inst]))

    # Fix bad_ir to validate MovToXmm range directly via _validate_node
    from strata.ir.validator import _validate_node
    with pytest.raises(IRValidationError, match="0..15"):
        _validate_node(
            {"node": "MovToXmm", "layer": "core1", "xmm": 16, "src": "rax", "span": {"file": "t.core", "line": 1, "col": 1}, "tags": []},
            "core1",
        )


def test_stage0_windows_protect_hides_plaintext(tmp_path: Path) -> None:
    out_exe = tmp_path / "hello_prot.exe"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "strata.cli",
            "build",
            "--target",
            "windows-x86_64",
            "--protect",
            str(REPO_ROOT / "examples" / "hello.core"),
            "-o",
            str(out_exe),
        ],
        cwd=str(REPO_ROOT),
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")},
        check=True,
    )
    data = out_exe.read_bytes()
    assert data[:2] == b"MZ"
    assert b"Hello, STRATA!" not in data
    # Verify XOR key recovers plaintext from .rodata
    import hashlib
    expected_digest = hashlib.sha256(b".rodata.0\x00Hello, STRATA!\n").digest()
    xkey = expected_digest[0] if expected_digest[0] != 0 else (expected_digest[1] or 0xA5)
    enc = bytes(b ^ xkey for b in b"Hello, STRATA!\n")
    assert enc in data


def test_native_launcher_version_matches_package() -> None:
    from strata import __version__

    _need_bootstrapped()
    cli_bin = REPO_ROOT / "build" / "strata"
    for flag in ("--version", "-v"):
        proc = subprocess.run([str(cli_bin), flag], capture_output=True, text=True, check=True, env={})
        assert proc.stdout == f"strata {__version__}\n"
        assert proc.stderr == ""


def test_syntax_s1_parity_stage0_and_stage2(tmp_path: Path) -> None:
    _need_bootstrapped()
    src = tmp_path / "syntax_s1.core"
    src.write_text(
        "var counter: i64 = 10\n"
        "var total: i64\n"
        "\n"
        "fn add_pos(d: i64) {\n"
        "    if d < 0 { return }\n"
        "    counter += d\n"
        "}\n"
        "\n"
        "fn shadow_param(counter: i64) -> i64 {\n"
        "    return counter + 1\n"
        "}\n"
        "\n"
        "fn check_cond(a: i64, b: i64, c: i64) -> i64 {\n"
        "    if (a == 1 and b == 2) or c == 9 { return 1 }\n"
        "    return 0\n"
        "}\n"
        "\n"
        "fn check_nested(a: i64, b: i64, c: i64) -> i64 {\n"
        "    if ((a == 1 or b == 2) and c == 9) { return 1 }\n"
        "    return 0\n"
        "}\n"
        "\n"
        "add_pos(5)\n"
        "add_pos(-3)\n"
        "for i in 0..4 {\n"
        "    if i == 2 { continue }\n"
        "    total += i\n"
        "}\n"
        'print("{counter}")\n'
        'print("{total}")\n'
        "print(shadow_param(100))\n"
        'print("{counter}")\n'
        "print(check_cond(1, 2, 0))\n"
        "print(check_cond(0, 0, 9))\n"
        "print(check_cond(1, 0, 0))\n"
        "print(check_nested(0, 2, 9))\n"
        "print(check_nested(0, 2, 0))\n",
        encoding="utf-8",
    )
    r0 = subprocess.run(
        [sys.executable, "-m", "strata.cli", "run", str(src)],
        cwd=str(REPO_ROOT),
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")},
        capture_output=True,
        text=True,
        check=True,
    )
    bin2 = tmp_path / "syntax_s1_s2"
    subprocess.run([str(REPO_ROOT / "build" / "stratac"), str(src), str(bin2)], check=True)
    r2 = subprocess.run([str(bin2)], capture_output=True, text=True, check=True)
    expected = "15\n4\n101\n15\n1\n1\n0\n1\n0\n"
    assert r0.stdout == expected
    assert r2.stdout == expected


def test_syntax_s2_expr_fn_and_multi_var_parity(tmp_path: Path) -> None:
    """S2 syntax: single-expression `fn = expr` and multi-var `var a, b, c: i64 [= init]`."""
    _need_bootstrapped()
    stratac = REPO_ROOT / "build" / "stratac"
    assert stratac.exists()
    src = tmp_path / "syntax_s2.core"
    src.write_text(
        "var a, b, c: i64\n"
        "var x, y: i64 = 7\n"
        "\n"
        "fn add3(p: i64, q: i64, r: i64) -> i64 = p + q + r\n"
        "fn abs_v(v: i64) -> i64 = if v < 0 { 0 - v } else { v }\n"
        "fn bump() { a += 10 }\n"
        "fn inc_all(d: i64) {\n"
        "    a += d\n"
        "    b += d * 2\n"
        "    c += d * 3\n"
        "}\n"
        "\n"
        "bump()\n"
        "inc_all(5)\n"
        'print("{a}")\n'
        'print("{b}")\n'
        'print("{c}")\n'
        'print("{x}")\n'
        'print("{y}")\n'
        "print(add3(a, b, c))\n"
        "print(abs_v(-42))\n",
        encoding="utf-8",
    )
    r0 = subprocess.run(
        [sys.executable, "-m", "strata.cli", "run", str(src)],
        cwd=str(REPO_ROOT),
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")},
        capture_output=True,
        text=True,
        check=True,
    )
    bin2 = tmp_path / "syntax_s2_s2"
    subprocess.run([str(stratac), str(src), str(bin2)], check=True)
    r2 = subprocess.run([str(bin2)], capture_output=True, text=True, check=True)
    expected = "15\n10\n15\n7\n7\n40\n42\n"
    assert r0.stdout == expected
    assert r2.stdout == expected


def test_syntax_s3_table_init_and_diamond_import_parity(tmp_path: Path) -> None:
    """S3: static `table T[N] = [...]` (incl. hex/neg/multiline/imported) & diamond-import dedup."""
    _need_bootstrapped()
    stratac = REPO_ROOT / "build" / "stratac"

    leaf = tmp_path / "leaf.core"
    leaf.write_text(
        "table lut[4] = [\n"
        "    0x428a2f98, -7,\n"
        "    0, 123456,\n"
        "]\n"
        "fn get_lut(i: i64) -> i64 = lut.v[i]\n",
        encoding="utf-8",
    )
    mid = tmp_path / "mid.core"
    mid.write_text(
        "import leaf\n"
        "fn mid_sum() -> i64 = leaf.get_lut(1) + leaf.get_lut(3)\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.core"
    main.write_text(
        "import mid\n"
        "import leaf\n"
        "print(leaf.get_lut(0))\n"
        "print(leaf.get_lut(1))\n"
        "print(leaf.get_lut(2))\n"
        "print(mid.mid_sum())\n"
        'test "imported table init preserved in test mode" {\n'
        "    assert(leaf.get_lut(0) == 0x428a2f98)\n"
        "    assert(mid.mid_sum() == 123449)\n"
        "}\n",
        encoding="utf-8",
    )
    expected = "1116352408\n-7\n0\n123449\n"

    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
    r0 = subprocess.run([sys.executable, "-m", "strata.cli", "run", str(main)], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=True)
    assert r0.stdout == expected

    t0 = subprocess.run([sys.executable, "-m", "strata.cli", "test", str(main)], cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, check=True)
    assert "PASS" in t0.stdout

    bin2 = tmp_path / "s3_run"
    subprocess.run([str(stratac), str(main), str(bin2)], check=True)
    r2 = subprocess.run([str(bin2)], capture_output=True, text=True, check=True)
    assert r2.stdout == expected

    tbin2 = tmp_path / "s3_test"
    subprocess.run([str(stratac), "--test", str(main), str(tbin2)], check=True)
    t2 = subprocess.run([str(tbin2)], capture_output=True, text=True, check=True)
    assert "PASS" in t2.stdout
