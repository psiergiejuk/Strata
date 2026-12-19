from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_strata_new_creates_runnable_and_testable_project(tmp_path: Path):
    proj_dir = tmp_path / "my_app"
    res = subprocess.run(
        [str(REPO_ROOT / "strata"), "new", str(proj_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    main_core = proj_dir / "main.core"
    assert main_core.exists()
    assert (proj_dir / "README.md").exists()

    # Built-in tests in scaffolded project pass out of the box
    test_res = subprocess.run(
        [str(REPO_ROOT / "strata"), "test", str(main_core)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert test_res.returncode == 0
    assert "PASS" in test_res.stdout

    # Scaffolded project runs natively out of the box
    run_res = subprocess.run(
        [str(REPO_ROOT / "strata"), "run", str(main_core)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run_res.returncode == 0
    assert "Hello from my_app!" in run_res.stdout
