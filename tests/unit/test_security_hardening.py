"""Regression tests for v0.7.0 package manager, verify-sig, @must_close, and stratac CLI hardening."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from strata.frontend.modules import resolve_imports
from strata.frontend.parser import parse
from strata.ir.span import ContractError, ModuleError
from strata.pipeline import compile_to_elf64
from strata.project import compute_core_tree_sha256, fetch_dependencies, load_project

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=str(cwd or REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "bad_name",
    ["../escape", "a/b", "a\\b", "-flag", ".hidden", ""],
)
def test_project_rejects_unsafe_dependency_names(tmp_path: Path, bad_name: str):
    (tmp_path / "strata.toml").write_text(
        '[project]\nname = "app"\nversion = "0.1.0"\nentry = "main.core"\n\n'
        "[dependencies]\n"
        f'"{bad_name}" = {{ path = "../pkg" }}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid dependency name"):
        load_project(tmp_path)


@pytest.mark.parametrize(
    "bad_url",
    [
        "--upload-pack=sh",
        "-c=foo",
        "ext::sh -c id",
        "git://insecure.example/repo.git",
        "https://example.com/repo.git\n--bad",
    ],
)
def test_project_rejects_unsafe_git_urls(tmp_path: Path, bad_url: str):
    (tmp_path / "strata.toml").write_text(
        '[project]\nname = "app"\nversion = "0.1.0"\nentry = "main.core"\n\n'
        "[dependencies]\n"
        f'pkg = {{ git = {json.dumps(bad_url)} }}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="(Invalid git URL|Disallowed git URL scheme)"):
        load_project(tmp_path)


@pytest.mark.parametrize(
    "bad_rev",
    ["--upload-pack=sh", "-q", "main branch", ""],
)
def test_project_rejects_unsafe_git_revs(tmp_path: Path, bad_rev: str):
    (tmp_path / "strata.toml").write_text(
        '[project]\nname = "app"\nversion = "0.1.0"\nentry = "main.core"\n\n'
        "[dependencies]\n"
        f'pkg = {{ git = "https://example.com/repo.git", rev = {json.dumps(bad_rev)} }}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid git rev"):
        load_project(tmp_path)


def test_project_rejects_invalid_sha256_and_ignores_symlinks(tmp_path: Path):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "lib.core").write_text("pub fn ok() -> i64 { return 1 }\n", encoding="utf-8")
    outside = tmp_path / "secret.core"
    outside.write_text("pub fn leak() -> i64 { return 99 }\n", encoding="utf-8")
    (pkg / "evil.core").symlink_to(outside)

    # Symlink file must NOT affect tree digest
    sha_with_sym = compute_core_tree_sha256(pkg)
    (pkg / "evil.core").unlink()
    sha_without_sym = compute_core_tree_sha256(pkg)
    assert sha_with_sym == sha_without_sym

    # Importing a symlink inside a dependency must fail with ModuleError
    (pkg / "evil.core").symlink_to(outside)
    app = tmp_path / "app"
    app.mkdir()
    src = "import pkg.evil\nprint(0)\nexit(0)\n"
    with pytest.raises(ModuleError, match="symlink"):
        resolve_imports(parse(src, "main.core"), base_dir=app, dep_dirs={"pkg": pkg})

    # Invalid sha256 string rejected by load_project
    (app / "strata.toml").write_text(
        '[project]\nname = "app"\nversion = "0.1.0"\nentry = "main.core"\n\n'
        "[dependencies]\n"
        'pkg = { path = "../pkg", sha256 = "not-hex" }\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid sha256"):
        load_project(app)


def test_fetch_git_cleans_up_on_checkout_failure(tmp_path: Path):
    repo = tmp_path / "src_repo"
    repo.mkdir()
    (repo / "lib.core").write_text("pub fn x() -> i64 { return 7 }\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@strata.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
    subprocess.run(["git", "add", "lib.core"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    app = tmp_path / "app"
    app.mkdir()
    (app / "strata.toml").write_text(
        '[project]\nname = "app"\nversion = "0.1.0"\nentry = "main.core"\n\n'
        "[dependencies]\n"
        f'pkg = {{ git = "{repo.as_uri()}", rev = "nonexistent_rev_xyz" }}\n',
        encoding="utf-8",
    )
    proj = load_project(app)
    with pytest.raises(RuntimeError, match="git checkout"):
        fetch_dependencies(proj)
    assert not (proj.deps_dir / "pkg").exists()


def test_verify_sig_rejects_bool_size_and_non_string_fields(tmp_path: Path):
    bin_path = tmp_path / "one"
    bin_path.write_bytes(b"X")
    sha = hashlib.sha256(b"X").hexdigest()
    mac = hmac.new(b"k", b"X", hashlib.sha256).hexdigest()

    # Bool True == 1 must NOT pass size check for 1-byte file
    Path(f"{bin_path}.sig").write_text(
        json.dumps({"algorithm": "HMAC-SHA256", "size": True, "sha256": sha, "hmac": mac}),
        encoding="utf-8",
    )
    r_bool = _run_cli("verify-sig", "--json", str(bin_path), "--key", "k")
    assert r_bool.returncode == 1
    assert json.loads(r_bool.stdout)["ok"] is False

    # Valid int size passes
    Path(f"{bin_path}.sig").write_text(
        json.dumps({"algorithm": "HMAC-SHA256", "size": 1, "sha256": sha, "hmac": mac}),
        encoding="utf-8",
    )
    r_ok = _run_cli("verify-sig", "--json", str(bin_path), "--key", "k")
    assert r_ok.returncode == 0
    assert json.loads(r_ok.stdout)["ok"] is True


def test_must_close_rejects_query_prefixes_ending_with_close():
    src = (
        "@must_close\n"
        "fn open_h() -> i64 { return 1 }\n"
        "fn is_close(h: i64) -> i64 { return 1 }\n"
        "fn leak() -> i64 {\n"
        "    h = open_h()\n"
        "    is_close(h)\n"
        "    return 0\n"
        "}\n"
        "print(leak())\n"
        "exit(0)\n"
    )
    with pytest.raises(ContractError, match="never closed"):
        compile_to_elf64(src, filename="must_close_query.core", base_dir=REPO_ROOT)


def test_stratac_rejects_bogus_5arg_flags_and_accepts_exact_target(tmp_path: Path):
    stratac0 = tmp_path / "stratac0"
    stratac1 = tmp_path / "stratac1"
    stratac2 = tmp_path / "stratac2"
    r0 = _run_cli("build", str(REPO_ROOT / "compiler" / "stratac.core"), "-o", str(stratac0))
    assert r0.returncode == 0, r0.stderr

    # Self-hosting fixed point (Stage 1 == Stage 2)
    r1 = subprocess.run([str(stratac0), str(REPO_ROOT / "compiler" / "stratac.core"), str(stratac1)], capture_output=True, text=True)
    assert r1.returncode == 0, r1.stderr + r1.stdout
    r2 = subprocess.run([str(stratac1), str(REPO_ROOT / "compiler" / "stratac.core"), str(stratac2)], capture_output=True, text=True)
    assert r2.returncode == 0, r2.stderr + r2.stdout
    assert stratac1.read_bytes() == stratac2.read_bytes()

    sample = tmp_path / "hello.core"
    sample.write_text("print(42)\nexit(0)\n", encoding="utf-8")

    # Fragile prefix match `--bogus win` must now fail with exit code 2
    r_bad = subprocess.run([str(stratac1), "--bogus", "win", str(sample), str(tmp_path / "out_bad")], capture_output=True, text=True)
    assert r_bad.returncode == 2
    assert "unknown flag/target" in (r_bad.stdout + r_bad.stderr)

    # Bad target name with valid flag must also fail with exit code 2
    r_bad_t = subprocess.run([str(stratac1), "--target", "windows-arm64", str(sample), str(tmp_path / "out_bad2")], capture_output=True, text=True)
    assert r_bad_t.returncode == 2

    # Valid --target windows-x86_64 emits PE32+ starting with MZ
    win_out = tmp_path / "hello.exe"
    r_win = subprocess.run([str(stratac1), "--target", "windows-x86_64", str(sample), str(win_out)], capture_output=True, text=True)
    assert r_win.returncode == 0, r_win.stdout + r_win.stderr
    assert win_out.read_bytes()[:2] == b"MZ"

    # Valid --target linux-x86_64 emits ELF64 starting with \x7fELF
    lin_out = tmp_path / "hello_lin"
    r_lin = subprocess.run([str(stratac1), "--target", "linux-x86_64", str(sample), str(lin_out)], capture_output=True, text=True)
    assert r_lin.returncode == 0, r_lin.stdout + r_lin.stderr
    assert lin_out.read_bytes()[:4] == b"\x7fELF"
