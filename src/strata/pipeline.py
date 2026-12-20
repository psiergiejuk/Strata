from __future__ import annotations

from pathlib import Path
from typing import Any

from strata.backend.elf64 import emit_from_core0
from strata.backend.pe64 import emit_pe64_from_core0
from strata.frontend.modules import resolve_imports
from strata.frontend.parser import parse
from strata.passes import core1_to_core0, core2_to_core1, core3_to_core2, core4_to_core3


def compile_all_layers(
    source: str,
    filename: str = "<stdin>",
    *,
    arch: str = "x86_64",
    base_dir: Path | None = None,
    test_mode: bool = False,
    debug: bool = False,
    bench_mode: bool = False,
    protect: bool = False,
    target: str = "linux-x86_64",
) -> dict[str, dict[str, Any]]:
    """Run the full canonical lowering cascade Core 4 -> Core 3 -> Core 2 -> Core 1 -> Core 0."""
    c4 = resolve_imports(parse(source, filename=filename), base_dir=base_dir)
    c3 = core4_to_core3.lower(c4, test_mode=test_mode, debug=debug, bench_mode=bench_mode)
    c2 = core3_to_core2.lower(c3, bounds_check=debug)
    c1 = core2_to_core1.lower(c2, arch=arch, protect=protect, target=target)
    c0 = core1_to_core0.lower(c1, target=target)
    return {
        "core4": c4,
        "core3": c3,
        "core2": c2,
        "core1": c1,
        "core0": c0,
    }


def compile_to_elf64(
    source: str,
    filename: str = "<stdin>",
    *,
    arch: str = "x86_64",
    base_dir: Path | None = None,
    test_mode: bool = False,
    debug: bool = False,
    bench_mode: bool = False,
    protect: bool = False,
    target: str = "linux-x86_64",
) -> bytes:
    """Compile STRATA source code to a standalone Linux ELF64 or Windows PE32+ executable."""
    layers = compile_all_layers(
        source,
        filename=filename,
        arch=arch,
        base_dir=base_dir,
        test_mode=test_mode,
        debug=debug,
        bench_mode=bench_mode,
        protect=protect,
        target=target,
    )
    if target == "windows-x86_64":
        return emit_pe64_from_core0(layers["core0"])
    return emit_from_core0(layers["core0"], debug=debug)
