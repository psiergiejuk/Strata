from __future__ import annotations

import os
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_file_read_and_write_buf_and_executable_mode(run_elf, tmp_path: Path):
    in_file = tmp_path / "input.txt"
    out_file = tmp_path / "output.bin"
    in_file.write_bytes(b"hello STRATA")

    src = (
        "buf data[1024]\n"
        f'rfd = file_open("{in_file}", "r")\n'
        "n = file_read(rfd, data, 1024)\n"
        "file_close(rfd)\n"
        "# Uppercase first byte: 'h' (104) -> 'H' (72)\n"
        "data[0] = 72\n"
        f'wfd = file_open("{out_file}", "wx")\n'
        "written = file_write_buf(wfd, data, n)\n"
        "file_close(wfd)\n"
        "print(n)\n"
        "print(written)\n"
        "exit(n)\n"
    )
    layers = compile_all_layers(src, filename="buf_io.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="buf_io")

    assert proc.returncode == 12
    assert proc.stdout.decode() == "12\n12\n"
    assert out_file.read_bytes() == b"Hello STRATA"
    assert (os.stat(out_file).st_mode & 0o111) != 0

    # Also verify Core 2 interpreter parity
    out_file.unlink()
    interp_rc, interp_out = exec_core2(layers["core2"])
    assert interp_rc == 12
    assert interp_out == "12\n12\n"
    assert out_file.read_bytes() == b"Hello STRATA"
    assert (os.stat(out_file).st_mode & 0o111) != 0
