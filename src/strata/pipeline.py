from __future__ import annotations

from pathlib import Path
from typing import Any

from strata.backend.elf64 import emit_from_core0
from strata.backend.pe64 import emit_pe64_from_core0
from strata.backend.suef import pack_suef
from strata.frontend.modules import resolve_imports
from strata.frontend.parser import parse
from strata.passes import core1_to_core0, core2_to_core1, core3_to_core2, core4_to_core3, optimizer


def compile_all_layers(
    source: str,
    filename: str = "<stdin>",
    *,
    arch: str = "x86_64",
    base_dir: Path | None = None,
    dep_dirs: dict[str, Path] | None = None,
    test_mode: bool = False,
    debug: bool = False,
    bench_mode: bool = False,
    protect: bool = False,
    target: str = "linux-x86_64",
    optimize: bool = True,
) -> dict[str, dict[str, Any]]:
    """Run the full canonical lowering cascade Core 4 -> Core 3 -> Core 2 -> Core 1 -> Core 0."""
    c4 = resolve_imports(parse(source, filename=filename), base_dir=base_dir, dep_dirs=dep_dirs)
    c3 = core4_to_core3.lower(c4, test_mode=test_mode, debug=debug, bench_mode=bench_mode, target=target)
    c2 = core3_to_core2.lower(c3, bounds_check=debug)
    if optimize and not debug:
        c2 = optimizer.optimize_core2(c2)
    c1 = core2_to_core1.lower(c2, arch=arch, protect=protect, target=target)
    if optimize and not debug:
        c1 = optimizer.optimize_core1(c1)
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
    dep_dirs: dict[str, Path] | None = None,
    test_mode: bool = False,
    debug: bool = False,
    bench_mode: bool = False,
    protect: bool = False,
    target: str = "linux-x86_64",
) -> bytes:
    """Compile STRATA source code to Linux ELF64, Windows PE32+, or SUEF v1 universal x86-64 binary."""
    if target == "universal-x86_64":
        return compile_to_universal_x86_64(
            source,
            filename=filename,
            base_dir=base_dir,
            dep_dirs=dep_dirs,
            test_mode=test_mode,
            debug=debug,
            bench_mode=bench_mode,
            protect=protect,
        )
    layers = compile_all_layers(
        source,
        filename=filename,
        arch=arch,
        base_dir=base_dir,
        dep_dirs=dep_dirs,
        test_mode=test_mode,
        debug=debug,
        bench_mode=bench_mode,
        protect=protect,
        target=target,
    )
    if target == "windows-x86_64":
        return emit_pe64_from_core0(layers["core0"])
    return emit_from_core0(layers["core0"], debug=debug)


def compile_to_universal_x86_64(
    source: str,
    filename: str = "<stdin>",
    *,
    base_dir: Path | None = None,
    dep_dirs: dict[str, Path] | None = None,
    test_mode: bool = False,
    debug: bool = False,
    bench_mode: bool = False,
    protect: bool = False,
) -> bytes:
    """Compile STRATA source into a 1-file SUEF v1 Universal Binary (Windows PE32+ + Linux ELF64)."""
    win_layers = compile_all_layers(
        source,
        filename=filename,
        arch="x86_64",
        base_dir=base_dir,
        dep_dirs=dep_dirs,
        test_mode=test_mode,
        debug=debug,
        bench_mode=bench_mode,
        protect=protect,
        target="windows-x86_64",
    )
    lin_layers = compile_all_layers(
        source,
        filename=filename,
        arch="x86_64",
        base_dir=base_dir,
        dep_dirs=dep_dirs,
        test_mode=test_mode,
        debug=debug,
        bench_mode=bench_mode,
        protect=protect,
        target="linux-x86_64",
    )
    pe64_bytes = emit_pe64_from_core0(win_layers["core0"], universal_magic=True)
    elf64_bytes = emit_from_core0(lin_layers["core0"], debug=debug)
    return pack_suef(pe64_bytes, {"linux-x86_64": elf64_bytes})
