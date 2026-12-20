from __future__ import annotations

import inspect
import shutil
import subprocess
from pathlib import Path

from strata.backend.elf64 import emit_elf64, emit_from_core0
from strata.pipeline import compile_all_layers


def test_emit_elf64_has_no_rwx_escape_hatch():
    sig = inspect.signature(emit_elf64)
    assert "writable" not in sig.parameters
    blob = emit_elf64(b"\x90")
    # p_flags of PT_LOAD #1 is at offset 64 + 4 = 68 (u32 LE): must be PF_R | PF_X (5), never RWX (7)
    p_flags = int.from_bytes(blob[68:72], "little")
    assert p_flags == 5


def test_elf64_enforces_wx_split_pt_load_for_globals(tmp_path: Path):
    src = (
        "buf b[64]\n"
        "fn write_val() -> i64 {\n"
        "  b[0] = 42\n"
        "  return b[0]\n"
        "}\n"
        'print("WX OK")\n'
        "exit(write_val())\n"
    )
    layers = compile_all_layers(src, filename="wx_test.core")
    exe = tmp_path / "wx_test"
    exe.write_bytes(emit_from_core0(layers["core0"]))
    exe.chmod(0o755)

    run = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
    assert run.returncode == 42
    assert run.stdout == "WX OK\n"

    if shutil.which("readelf"):
        ph = subprocess.run(["readelf", "-l", str(exe)], capture_output=True, text=True, check=False)
        assert ph.returncode == 0
        # Strict W^X: must have R E and RW segments, NEVER RWE!
        assert "RWE" not in ph.stdout
        assert "R E" in ph.stdout
        assert "RW " in ph.stdout
