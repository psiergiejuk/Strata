from __future__ import annotations

from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_std_os_getpid_and_time_native(run_elf):
    src = (
        "import std.os\n"
        "pid = os.getpid()\n"
        "now = os.time()\n"
        "print(pid)\n"
        "print(now)\n"
        "if pid > 0 and now > 1700000000 {\n"
        "  exit(42)\n"
        "}\n"
        "exit(1)\n"
    )
    layers = compile_all_layers(src, filename="os_pid.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="os_pid")
    assert proc.returncode == 42
    lines = proc.stdout.decode().strip().splitlines()
    assert len(lines) == 2
    assert int(lines[0]) > 0
    assert int(lines[1]) > 1_700_000_000

    # Byte-for-byte match against GNU as oracle
    custom_text = b"".join(bytes.fromhex(i["bytes"]) for i in layers["core0"]["instructions"])
    assert custom_text == assemble_text_bytes(core1_to_gas(layers["core1"]))


def test_std_os_mkdir_rename_exists_remove_rmdir(tmp_path: Path, run_elf):
    d_native = tmp_path / "native_dir"
    d_interp = tmp_path / "interp_dir"

    def make_src(d: Path) -> str:
        f1 = d / "a.txt"
        f2 = d / "b.txt"
        return (
            f'os.mkdir("{d}")\n'
            f'fd = file_open("{f1}", 1)\n'
            'file_write(fd, "ok\\n")\n'
            "file_close(fd)\n"
            f'os.rename("{f1}", "{f2}")\n'
            f'e1 = os.exists("{f1}")\n'
            f'e2 = os.exists("{f2}")\n'
            f'os.remove("{f2}")\n'
            f'os.rmdir("{d}")\n'
            f'e3 = os.exists("{d}")\n'
            "exit(e1 * 100 + e2 * 10 + e3)\n"
        )

    native_layers = compile_all_layers(make_src(d_native), filename="os_fs.core")
    proc = run_elf(emit_from_core0(native_layers["core0"]), name="os_fs")

    interp_layers = compile_all_layers(make_src(d_interp), filename="os_fs.core")
    interp_rc, _ = exec_core2(interp_layers["core2"])

    # e1=0 (renamed away), e2=1 (exists), e3=0 (removed) -> 0*100 + 1*10 + 0 = 10
    assert proc.returncode == interp_rc == 10
    assert not d_native.exists()
    assert not d_interp.exists()

    # Byte-for-byte match against GNU as oracle
    core0 = native_layers["core0"]
    custom_text = b"".join(bytes.fromhex(i["bytes"]) for i in core0["instructions"])
    custom_ro = b"".join(bytes.fromhex(e["bytes"]) for e in core0.get("rodata", []))
    assert custom_text + custom_ro == assemble_text_bytes(core1_to_gas(native_layers["core1"]))
