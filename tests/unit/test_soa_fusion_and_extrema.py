from __future__ import annotations

from strata.backend.elf64 import emit_from_core0
from strata.interp.core2_interp import run_core2
from strata.pipeline import compile_all_layers


def test_table_min_max_and_fused_filter_sum(run_elf):
    src = (
        "table sensors[8] {\n"
        "  temp: i64\n"
        "  limit: i64\n"
        "  weight: i64\n"
        "}\n"
        "for i in 0..8 {\n"
        "  sensors.temp[i] = (i - 2) * 10\n"
        "  sensors.limit[i] = 25\n"
        "  sensors.weight[i] = i + 1\n"
        "}\n"
        "lo = sensors.min(temp)\n"
        "hi = sensors.max(temp)\n"
        "hot_w = sensors.filter(temp > limit).sum(weight)\n"
        'print("min={lo} max={hi} hot_w={hot_w}")\n'
        "exit(hi + lo + hot_w)\n"
    )
    layers = compile_all_layers(src, filename="soa_fusion.core")

    # Verify native ELF64 execution
    proc = run_elf(emit_from_core0(layers["core0"]), name="soa_fusion")
    # temps: -20, -10, 0, 10, 20, 30, 40, 50 -> min=-20, max=50
    # temp > 25: i=5,6,7 -> weights 6+7+8 = 21
    # exit: 50 + (-20) + 21 = 51
    assert proc.returncode == 51
    assert proc.stdout.decode() == "min=-20 max=50 hot_w=21\n"

    # Verify Core 2 interpreter matches native ELF64
    assert run_core2(layers["core2"]) == 51
