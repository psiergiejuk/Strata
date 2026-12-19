from __future__ import annotations

import subprocess
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.pipeline import compile_all_layers

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_debug_bounds_check_panics_on_buf_oob(tmp_path: Path):
    prog = tmp_path / "oob_buf.core"
    exe = tmp_path / "oob_buf"
    prog.write_text(
        "buf b[4]\n"
        "i = 4\n"
        "b[i] = 99\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    build = subprocess.run(
        [str(REPO_ROOT / "strata"), "build", "-g", str(prog), "-o", str(exe)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
    assert run.returncode == 101
    assert "PANIC: index out of bounds at oob_buf.core:3" in run.stderr


def test_debug_bounds_check_panics_on_table_negative_index(tmp_path: Path):
    prog = tmp_path / "oob_tbl.core"
    exe = tmp_path / "oob_tbl"
    prog.write_text(
        "table t[8] {\n"
        "  v: i64\n"
        "}\n"
        "i = -1\n"
        "x = t.v[i]\n"
        "exit(x)\n",
        encoding="utf-8",
    )
    build = subprocess.run(
        [str(REPO_ROOT / "strata"), "build", "-g", str(prog), "-o", str(exe)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
    assert run.returncode == 101
    assert "PANIC: index out of bounds at oob_tbl.core:5" in run.stderr


def test_debug_bounds_check_allows_valid_access(run_elf):
    src = (
        "buf b[4]\n"
        "b[0] = 10\n"
        "b[3] = 32\n"
        "exit(b[0] + b[3])\n"
    )
    layers = compile_all_layers(src, filename="ok_buf.core", debug=True)
    proc = run_elf(emit_from_core0(layers["core0"], debug=True), name="ok_buf")
    assert proc.returncode == 42
