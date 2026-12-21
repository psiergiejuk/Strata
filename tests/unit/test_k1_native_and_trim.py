"""Tests for Step 1 native CLI delegation & Python CLI trimming:
- native `strata-exec --inspect` JSON schema matches Python `strata inspect --json`
- `strata inspect --json` delegates to `build/strata-exec`
- `strata build --native --target universal-x86_64` and `--target all` (zero Python backend/packer)
- `strata run --native`, `strata test --native --json`, and `STRATA_NATIVE=1`
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from strata.pipeline import compile_to_elf64

REPO_ROOT = Path(__file__).resolve().parents[2]
STRATAC_SRC = REPO_ROOT / "compiler" / "stratac.core"


def _ensure_native_build(tmp_path: Path) -> tuple[dict[str, bool], bool]:
    bdir = REPO_ROOT / "build"
    created_dir = not bdir.exists()
    bdir.mkdir(exist_ok=True)
    existed = {
        "stratac": (bdir / "stratac").exists(),
        "strata-exec": (bdir / "strata-exec").exists(),
        "strata-pack": (bdir / "strata-pack").exists(),
    }
    if not existed["stratac"]:
        s0 = tmp_path / "stratac0"
        s0.write_bytes(
            compile_to_elf64(
                STRATAC_SRC.read_text(encoding="utf-8"),
                filename=STRATAC_SRC.name,
                base_dir=STRATAC_SRC.parent,
                target="linux-x86_64",
            )
        )
        s0.chmod(0o755)
        subprocess.run([str(s0), str(STRATAC_SRC), str(bdir / "stratac")], check=True)
        (bdir / "stratac").chmod(0o755)
    if not existed["strata-exec"]:
        subprocess.run([str(bdir / "stratac"), str(REPO_ROOT / "tools" / "strata_exec.core"), str(bdir / "strata-exec")], check=True)
        (bdir / "strata-exec").chmod(0o755)
    if not existed["strata-pack"]:
        subprocess.run([str(bdir / "stratac"), str(REPO_ROOT / "tools" / "strata_pack.core"), str(bdir / "strata-pack")], check=True)
        (bdir / "strata-pack").chmod(0o755)
    return existed, created_dir


def _cleanup_native_build(existed: dict[str, bool], created_dir: bool) -> None:
    bdir = REPO_ROOT / "build"
    for name, was_there in existed.items():
        p = bdir / name
        if not was_there and p.exists():
            p.unlink()
    if created_dir and bdir.exists() and not any(bdir.iterdir()):
        shutil.rmtree(bdir)


def _cli(*args: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src"), **(env_extra or {})}
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 native toolchain")
def test_native_inspect_universal_all_run_and_test(tmp_path: Path) -> None:
    existed, created_dir = _ensure_native_build(tmp_path)
    try:
        src = tmp_path / "app.core"
        src.write_text(
            """
fn double(x: i64) -> i64 {
    return x * 2
}

test "double works" {
    assert(double(21) == 42)
}

print("k1-ok-{double(21)}")
""",
            encoding="utf-8",
        )

        # 1) strata build --native --target universal-x86_64 --json (zero-Python SUEF v1!)
        univ = tmp_path / "app_univ.exe"
        b_univ = _cli("build", "--native", "--target", "universal-x86_64", "--json", str(src), "-o", str(univ))
        assert b_univ.returncode == 0, b_univ.stderr + b_univ.stdout
        u_data = json.loads(b_univ.stdout)
        assert u_data["ok"] is True
        assert u_data["target"] == "universal-x86_64"
        assert u_data["artifacts"][0]["bytes"] == univ.stat().st_size

        # 2) strata inspect --json delegates to build/strata-exec with exact Python-compatible keys
        insp = _cli("inspect", "--json", str(univ))
        assert insp.returncode == 0, insp.stderr + insp.stdout
        idata = json.loads(insp.stdout)
        assert idata["ok"] is True
        assert idata["command"] == "inspect"
        assert idata["format"] == "SUEF"
        assert idata["version"] == 1
        assert idata["file"] == "app_univ.exe"
        assert idata["total_size"] == univ.stat().st_size
        assert len(idata["slices"]) == 2
        assert all(sl["sha256_ok"] is True for sl in idata["slices"])

        # 3) Execute the zero-Python SUEF universal binary via native strata-exec
        ex = _cli("exec", str(univ))
        assert ex.returncode == 0, ex.stderr + ex.stdout
        assert ex.stdout.strip() == "k1-ok-42"

        # 4) strata build --native --target all --json
        both_base = tmp_path / "app_both"
        b_all = _cli("build", "--native", "--target", "all", "--json", str(src), "-o", str(both_base))
        assert b_all.returncode == 0, b_all.stderr + b_all.stdout
        a_data = json.loads(b_all.stdout)
        assert a_data["ok"] is True
        assert a_data["target"] == "all"
        assert {art["target"] for art in a_data["artifacts"]} == {"linux-x86_64", "windows-x86_64"}
        assert both_base.exists() and both_base.with_suffix(".exe").exists()

        # 5) strata run --native and STRATA_NATIVE=1
        rn = _cli("run", "--native", str(src))
        assert rn.returncode == 0, rn.stderr + rn.stdout
        assert rn.stdout.strip() == "k1-ok-42"

        rn_env = _cli("run", str(src), env_extra={"STRATA_NATIVE": "1"})
        assert rn_env.returncode == 0, rn_env.stderr + rn_env.stdout
        assert rn_env.stdout.strip() == "k1-ok-42"

        # 6) strata test --native --json
        tn = _cli("test", "--native", "--json", str(src))
        assert tn.returncode == 0, tn.stderr + tn.stdout
        tdata = json.loads(tn.stdout)
        assert tdata["ok"] is True
        assert tdata["command"] == "test"
        assert tdata["tests"]["passed"] == 1
        assert tdata["tests"]["failed"] == 0

        # 7) --native --protect now succeeds via Stage 2 STRATA Shield v1
        rej = _cli("build", "--native", "--protect", str(src), "-o", str(tmp_path / "shield_ok"))
        assert rej.returncode == 0, rej.stderr + rej.stdout
    finally:
        _cleanup_native_build(existed, created_dir)
