"""v0.8.0 tests: Stage 2 []u8 fat returns, module-scoped mod_id dispatch,
strict native .sig verification, `strata verify-sig --json` & `strata build --native`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from strata import __version__
from strata.pipeline import compile_to_elf64

REPO_ROOT = Path(__file__).resolve().parents[2]
STRATAC_SRC = REPO_ROOT / "compiler" / "stratac.core"


def _build_native_toolchain(tmp_path: Path) -> tuple[Path, Path, Path]:
    s0 = tmp_path / "stratac0"
    s1 = tmp_path / "stratac1"
    s2 = tmp_path / "stratac2"
    elf = compile_to_elf64(
        STRATAC_SRC.read_text(encoding="utf-8"),
        filename=STRATAC_SRC.name,
        base_dir=STRATAC_SRC.parent,
        target="linux-x86_64",
    )
    s0.write_bytes(elf)
    s0.chmod(0o755)
    subprocess.run([str(s0), str(STRATAC_SRC), str(s1)], check=True)
    subprocess.run([str(s1), str(STRATAC_SRC), str(s2)], check=True)
    assert s1.read_bytes() == s2.read_bytes()
    exec_bin = tmp_path / "strata-exec"
    pack_bin = tmp_path / "strata-pack"
    subprocess.run([str(s2), str(REPO_ROOT / "tools" / "strata_exec.core"), str(exec_bin)], check=True)
    subprocess.run([str(s2), str(REPO_ROOT / "tools" / "strata_pack.core"), str(pack_bin)], check=True)
    return s2, exec_bin, pack_bin


def test_version_is_080_and_matches_pyproject() -> None:
    assert __version__ == "0.8.0"
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "0.8.0"' in pyproject
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
    feat = subprocess.run(
        [sys.executable, "-m", "strata.cli", "features"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(feat.stdout)["version"] == "0.8.0"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 Stage 2 native compiler")
def test_stage2_slice_fat_returns_and_std_string_parity(tmp_path: Path) -> None:
    stratac2, _, _ = _build_native_toolchain(tmp_path)
    prog = tmp_path / "slice_ret.core"
    prog.write_text(
        """
import std.string

fn greeting() -> []u8 {
    return "hi-slice"
}

fn identity_sl(s: []u8) -> []u8 {
    return s
}

s = "   alpha,beta,gamma   "
t = string.trim(s)
tl = string.trim_left(s)
tr = string.trim_right(s)
p0 = string.split_nth(t, 44, 0)
p1 = string.split_nth(t, 44, 1)
p2 = string.split_nth(t, 44, 2)
p9 = string.split_nth(t, 44, 9)
g = greeting()
ig = identity_sl(g)
eq_ok = string.eq(p1, "beta")
print(t)
print(p0)
print(p1)
print(p2)
print(ig)
print("len={p9.len} eq={eq_ok} tl={tl.len} tr={tr.len}")
""",
        encoding="utf-8",
    )
    bin_s2 = tmp_path / "slice_ret_s2"
    subprocess.run([str(stratac2), str(prog), str(bin_s2)], check=True)
    r2 = subprocess.run([str(bin_s2)], capture_output=True, text=True, check=True)
    assert r2.stdout == (
        "alpha,beta,gamma\n"
        "alpha\n"
        "beta\n"
        "gamma\n"
        "hi-slice\n"
        "len=0 eq=1 tl=19 tr=19\n"
    )


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 Stage 2 native compiler")
def test_stage2_module_scoped_dispatch_prevents_collisions(tmp_path: Path) -> None:
    stratac2, _, _ = _build_native_toolchain(tmp_path)
    (tmp_path / "mod_a.core").write_text(
        "fn helper() -> i64 { return 111 }\nfn run_h() -> i64 { return helper() + 1 }\n",
        encoding="utf-8",
    )
    (tmp_path / "mod_b.core").write_text(
        "fn helper() -> i64 { return 222 }\nfn run_h() -> i64 { return helper() + 2 }\n",
        encoding="utf-8",
    )
    main_core = tmp_path / "main.core"
    main_core.write_text(
        """
import mod_a
import mod_b
fn helper() -> i64 { return 333 }
print("{helper()},{mod_a.helper()},{mod_b.helper()},{mod_a.run_h()},{mod_b.run_h()}")
""",
        encoding="utf-8",
    )
    out = tmp_path / "mod_test"
    subprocess.run([str(stratac2), str(main_core), str(out)], check=True)
    r = subprocess.run([str(out)], capture_output=True, text=True, check=True)
    assert r.stdout == "333,111,222,112,224\n"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 native toolchain")
def test_strict_sig_json_and_native_cli_verify_and_build(tmp_path: Path) -> None:
    stratac2, _, pack_bin = _build_native_toolchain(tmp_path)
    bdir = REPO_ROOT / "build"
    created_build = not bdir.exists()
    existed_pack = (bdir / "strata-pack").exists()
    existed_stratac = (bdir / "stratac").exists()
    try:
        bdir.mkdir(exist_ok=True)
        if not existed_pack:
            shutil.copy2(pack_bin, bdir / "strata-pack")
            (bdir / "strata-pack").chmod(0o755)
        if not existed_stratac:
            shutil.copy2(stratac2, bdir / "stratac")
            (bdir / "stratac").chmod(0o755)

        sample = tmp_path / "app.bin"
        sample.write_bytes(b"\x7fELFhello-v080")
        env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}

        s_proc = subprocess.run(
            [sys.executable, "-m", "strata.cli", "sign", "--json", "--key", "secret-k", str(sample)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(s_proc.stdout)["ok"] is True

        v_proc = subprocess.run(
            [sys.executable, "-m", "strata.cli", "verify-sig", "--json", "--key", "secret-k", str(sample)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(v_proc.stdout)["ok"] is True

        # Tampered .sig payloads must all fail strict JSON validation
        sig_path = Path(f"{sample}.sig")
        orig = sig_path.read_text(encoding="utf-8")
        data = json.loads(orig)
        bad_payloads = [
            json.dumps({**data, "algorithm": "MD5"}),
            json.dumps({**data, "size": 999}),
            orig + " trailing",
            orig.replace('"hmac":', '"sha256": "00", "hmac":'),
            json.dumps({**data, "extra": 1}),
            json.dumps({**data, "size": "15"}),
        ]
        for bad in bad_payloads:
            sig_path.write_text(bad, encoding="utf-8")
            bad_proc = subprocess.run(
                [sys.executable, "-m", "strata.cli", "verify-sig", "--json", "--key", "secret-k", str(sample)],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert bad_proc.returncode != 0, f"Expected failure for {bad!r}"
            assert json.loads(bad_proc.stdout)["ok"] is False

        # strata build --native produces working ELF64 and rejects --protect
        src = tmp_path / "nat.core"
        src.write_text('print("built-native-{20 + 22}")\n', encoding="utf-8")
        out_bin = tmp_path / "nat_bin"
        nb = subprocess.run(
            [sys.executable, "-m", "strata.cli", "build", "--native", str(src), "-o", str(out_bin)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert nb.returncode == 0
        run_nb = subprocess.run([str(out_bin)], capture_output=True, text=True, check=True)
        assert run_nb.stdout == "built-native-42\n"

        # strata build --native --protect now works via Stage 2 STRATA Shield v1
        prot_bin = tmp_path / "nat_prot"
        pr = subprocess.run(
            [sys.executable, "-m", "strata.cli", "build", "--native", "--protect", str(src), "-o", str(prot_bin)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert pr.returncode == 0, pr.stderr + pr.stdout
        assert subprocess.run([str(prot_bin)], capture_output=True, text=True, check=True).stdout == "built-native-42\n"
    finally:
        if not existed_pack and (bdir / "strata-pack").exists():
            (bdir / "strata-pack").unlink()
        if not existed_stratac and (bdir / "stratac").exists():
            (bdir / "stratac").unlink()
        if created_build and bdir.exists() and not any(bdir.iterdir()):
            shutil.rmtree(bdir)
