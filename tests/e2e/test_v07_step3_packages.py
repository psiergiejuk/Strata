from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from strata.project import compute_core_tree_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_v07_step3_path_dependency_fetch_lock_and_tamper_detection(tmp_path: Path):
    pkg = tmp_path / "mymath"
    pkg.mkdir()
    (pkg / "lib.core").write_text(
        "@pure\n"
        "pub fn double(x: i64) -> i64 { return x * 2 }\n",
        encoding="utf-8",
    )
    (pkg / "extra.core").write_text(
        "@pure\n"
        "pub fn inc(x: i64) -> i64 { return x + 1 }\n",
        encoding="utf-8",
    )
    expected_sha = compute_core_tree_sha256(pkg)

    app = tmp_path / "app"
    app.mkdir()
    (app / "strata.toml").write_text(
        '[project]\nname = "app"\nversion = "0.1.0"\nentry = "main.core"\n\n'
        "[dependencies]\n"
        f'mymath = {{ path = "../mymath", sha256 = "{expected_sha}" }}\n',
        encoding="utf-8",
    )
    (app / "main.core").write_text(
        "import mymath\n"
        "import mymath.extra\n"
        'test "dep functions work" {\n'
        "    assert(extra.inc(mymath.double(20)) == 41)\n"
        "}\n"
        "print(extra.inc(mymath.double(20)))\n"
        "exit(0)\n",
        encoding="utf-8",
    )

    # 1. strata fetch --json verifies SHA-256 and writes strata.lock
    cf = _run_cli("fetch", "--json", cwd=app)
    assert cf.returncode == 0, cf.stdout + cf.stderr
    fdata = json.loads(cf.stdout)
    assert fdata["ok"] is True
    assert fdata["dependencies"]["mymath"]["sha256"] == expected_sha
    assert (app / "strata.lock").is_file()

    # 2. strata test --json & strata run work with zero file arguments
    ct = _run_cli("test", "--json", cwd=app)
    assert ct.returncode == 0, ct.stdout + ct.stderr
    assert json.loads(ct.stdout)["ok"] is True

    cr = _run_cli("run", cwd=app)
    assert cr.returncode == 0, cr.stdout + cr.stderr
    assert cr.stdout.strip() == "41"

    # 3. Tamper detection: modifying mymath/lib.core fails SHA-256 verification
    (pkg / "lib.core").write_text(
        "@pure\n"
        "pub fn double(x: i64) -> i64 { return x * 3 }\n",
        encoding="utf-8",
    )
    cf_bad = _run_cli("fetch", "--json", cwd=app)
    assert cf_bad.returncode == 1
    bad_data = json.loads(cf_bad.stdout)
    assert bad_data["ok"] is False
    assert "SHA-256 mismatch" in bad_data["error"]


def test_v07_step3_git_pinned_dependency_fetch_and_run(tmp_path: Path):
    git_repo = tmp_path / "gitpkg_src"
    git_repo.mkdir()
    (git_repo / "lib.core").write_text(
        "pub fn magic() -> i64 { return 77 }\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q"], cwd=git_repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@strata.local"], cwd=git_repo, check=True)
    subprocess.run(["git", "config", "user.name", "STRATA Test"], cwd=git_repo, check=True)
    subprocess.run(["git", "add", "lib.core"], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=git_repo, check=True)
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=git_repo, text=True).strip()
    sha = compute_core_tree_sha256(git_repo)

    app = tmp_path / "git_app"
    app.mkdir()
    (app / "strata.toml").write_text(
        '[project]\nname = "git_app"\nversion = "0.1.0"\nentry = "main.core"\n\n'
        "[dependencies]\n"
        f'gitpkg = {{ git = "{git_repo.as_uri()}", rev = "{rev}", sha256 = "{sha}" }}\n',
        encoding="utf-8",
    )
    (app / "main.core").write_text(
        "import gitpkg\n"
        "print(gitpkg.magic())\n"
        "exit(0)\n",
        encoding="utf-8",
    )

    cf = _run_cli("fetch", "--json", cwd=app)
    assert cf.returncode == 0, cf.stdout + cf.stderr
    fdata = json.loads(cf.stdout)
    assert fdata["ok"] is True
    assert fdata["dependencies"]["gitpkg"]["rev"] == rev
    assert fdata["dependencies"]["gitpkg"]["sha256"] == sha

    cr = _run_cli("run", cwd=app)
    assert cr.returncode == 0, cr.stdout + cr.stderr
    assert cr.stdout.strip() == "77"
