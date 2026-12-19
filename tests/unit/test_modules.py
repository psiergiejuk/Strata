from __future__ import annotations

from pathlib import Path

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.ir.span import ModuleError
from strata.pipeline import compile_all_layers


def test_import_local_module_and_execute_native(tmp_path: Path, run_elf):
    (tmp_path / "helper.core").write_text(
        "fn double(x) {\n"
        "  return x * 2\n"
        "}\n"
        "fn quad(x) {\n"
        "  return double(double(x))\n"
        "}\n",
        encoding="utf-8",
    )
    main_src = (
        "import helper\n"
        "res = helper.quad(7) + helper.double(7)\n"
        "print(res)\n"
        "exit(res)\n"
    )
    main_file = tmp_path / "main.core"
    main_file.write_text(main_src, encoding="utf-8")

    layers = compile_all_layers(main_src, filename="main.core", base_dir=tmp_path)
    interp_rc, interp_out = exec_core2(layers["core2"])
    elf = emit_from_core0(layers["core0"])
    proc = run_elf(elf, name="mod_local")

    assert proc.returncode == interp_rc == 42
    assert proc.stdout.decode() == interp_out == "42\n"

    # Also verify byte-for-byte against GNU as oracle
    core0 = layers["core0"]
    custom = b"".join(bytes.fromhex(i["bytes"]) for i in core0["instructions"])
    assert custom == assemble_text_bytes(core1_to_gas(layers["core1"]))


def test_import_std_math_module(run_elf):
    src = (
        "import std.math\n"
        "a = math.abs(-15)\n"
        "b = math.clamp(200, 0, 27)\n"
        "exit(a + b)\n"
    )
    layers = compile_all_layers(src, filename="use_std.core")
    interp_rc, _ = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="use_std")
    assert proc.returncode == interp_rc == 42


def test_import_missing_module_raises_module_error(tmp_path: Path):
    src = "import does_not_exist\nexit(0)\n"
    with pytest.raises(ModuleError, match="does_not_exist") as exc:
        compile_all_layers(src, filename="bad.core", base_dir=tmp_path)
    assert exc.value.span is not None
    assert exc.value.span.line == 1


def test_import_cycle_raises_module_error(tmp_path: Path):
    (tmp_path / "a.core").write_text("import b\nfn fa(x) { return b.fb(x) }\n", encoding="utf-8")
    (tmp_path / "b.core").write_text("import a\nfn fb(x) { return a.fa(x) }\n", encoding="utf-8")
    with pytest.raises(ModuleError, match="[Cc]ircular"):
        compile_all_layers("import a\nexit(a.fa(1))\n", filename="main.core", base_dir=tmp_path)
