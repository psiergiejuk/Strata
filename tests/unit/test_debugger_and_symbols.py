from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.pipeline import compile_all_layers

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_strata_debug_breakpoints_step_print_and_backtrace(tmp_path: Path):
    prog = tmp_path / "dbg_sample.core"
    prog.write_text(
        "fn add(a: i64, b: i64) -> i64 {\n"
        "  sum = a + b\n"
        "  return sum\n"
        "}\n"
        "x = 10\n"
        "y = add(x, 32)\n"
        "exit(y)\n",
        encoding="utf-8",
    )
    cmds = "b 3\nc\nbt\np sum\nvars\nc\n"
    res = subprocess.run(
        [str(REPO_ROOT / "strata"), "debug", str(prog)],
        input=cmds,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 42, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert "Breakpoint 1 set at line 3" in res.stdout
    assert "Hit breakpoint at dbg_sample.core:3" in res.stdout
    assert "add" in res.stdout
    assert "sum = 42" in res.stdout


def test_assert_failure_includes_file_and_line(run_elf):
    src = (
        'test "math check" {\n'
        "  x = 1\n"
        "  assert(x == 2)\n"
        "}\n"
    )
    layers = compile_all_layers(src, filename="assert_loc.core", test_mode=True)
    proc = run_elf(emit_from_core0(layers["core0"]), name="assert_loc")
    assert proc.returncode == 1
    out = proc.stdout.decode()
    assert "ASSERT FAIL at assert_loc.core:3" in out
    assert "FAIL math check" in out


def test_build_with_debug_flag_emits_elf_symtab(tmp_path: Path):
    prog = tmp_path / "sym_demo.core"
    exe = tmp_path / "sym_demo"
    prog.write_text(
        "fn helper_fn(n: i64) -> i64 {\n"
        "  return n * 2\n"
        "}\n"
        "exit(helper_fn(21))\n",
        encoding="utf-8",
    )
    build = subprocess.run(
        [str(REPO_ROOT / "strata"), "build", "-g", str(prog), "-o", str(exe)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert build.returncode == 0, build.stderr
    assert exe.exists()

    # Executable runs normally
    run = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
    assert run.returncode == 42

    # ELF64 symbol table contains _start and helper_fn
    if shutil.which("readelf"):
        sym = subprocess.run(["readelf", "-s", str(exe)], capture_output=True, text=True, check=False)
        assert sym.returncode == 0
        assert "_start" in sym.stdout
        assert "helper_fn" in sym.stdout
