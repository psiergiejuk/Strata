from __future__ import annotations

import os
import subprocess
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.pipeline import compile_all_layers


def test_os_argc_argv_and_dynamic_file_open(tmp_path: Path):
    in_file = tmp_path / "src.core"
    out_file = tmp_path / "out.bin"
    in_file.write_bytes(b"exit(42)\n")

    src = (
        "buf data[1024]\n"
        "argc = os.argc()\n"
        "print(argc)\n"
        "if argc < 3 {\n"
        "  exit(1)\n"
        "}\n"
        "in_path = os.argv(1)\n"
        "out_path = os.argv(2)\n"
        "print(in_path)\n"
        'rfd = file_open(in_path, "r")\n'
        "n = file_read(rfd, data, 1024)\n"
        "file_close(rfd)\n"
        'wfd = file_open(out_path, "wx")\n'
        "file_write_buf(wfd, data, n)\n"
        "file_close(wfd)\n"
        "exit(n)\n"
    )
    layers = compile_all_layers(src, filename="cli_copy.core")
    exe = tmp_path / "cli_copy"
    exe.write_bytes(emit_from_core0(layers["core0"]))
    exe.chmod(0o755)

    res = subprocess.run(
        [str(exe), str(in_file), str(out_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 9
    assert res.stdout == f"3\n{in_file}\n"
    assert out_file.read_bytes() == b"exit(42)\n"
    assert (os.stat(out_file).st_mode & 0o111) != 0
