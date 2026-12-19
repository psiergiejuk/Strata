from __future__ import annotations

from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_file_write_read_and_close_native_and_interp(tmp_path: Path, run_elf):
    out_native = tmp_path / "native_out.txt"
    out_interp = tmp_path / "interp_out.txt"

    def make_src(target: Path) -> str:
        return (
            f'fd = file_open("{target}", 1)\n'
            'file_write(fd, "Hello, STRATA file!\\n")\n'
            "file_write(fd, 12345)\n"
            "file_close(fd)\n"
            f'in_fd = file_open("{target}", 0)\n'
            "n = file_read_to(in_fd, 1)\n"
            "file_close(in_fd)\n"
            "exit(n)\n"
        )

    native_layers = compile_all_layers(make_src(out_native), filename="fio.core")
    proc = run_elf(emit_from_core0(native_layers["core0"]), name="fio_native")

    interp_layers = compile_all_layers(make_src(out_interp), filename="fio.core")
    interp_rc, interp_out = exec_core2(interp_layers["core2"])

    expected_text = "Hello, STRATA file!\n12345\n"
    assert out_native.read_text(encoding="utf-8") == expected_text
    assert out_interp.read_text(encoding="utf-8") == expected_text
    assert proc.stdout.decode("utf-8") == interp_out == expected_text
    assert proc.returncode == interp_rc == len(expected_text.encode("utf-8"))

    # Byte-for-byte match against GNU as oracle
    core0 = native_layers["core0"]
    custom_text = b"".join(bytes.fromhex(i["bytes"]) for i in core0["instructions"])
    custom_ro = b"".join(bytes.fromhex(e["bytes"]) for e in core0.get("rodata", []))
    assert custom_text + custom_ro == assemble_text_bytes(core1_to_gas(native_layers["core1"]))


def test_file_open_missing_returns_negative_errno(tmp_path: Path, run_elf):
    missing = tmp_path / "does_not_exist.txt"
    src = (
        f'fd = file_open("{missing}", 0)\n'
        "if fd < 0 {\n"
        "  exit(42)\n"
        "}\n"
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="fio_err.core")
    interp_rc, _ = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="fio_err")
    assert proc.returncode == interp_rc == 42
