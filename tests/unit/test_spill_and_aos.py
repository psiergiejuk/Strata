from __future__ import annotations

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers
from strata.xray.printer import render_xray_all


def test_stack_spilling_handles_ten_simultaneously_live_variables(run_elf):
    # All 10 variables are simultaneously live until the final sum -> forces 5 stack spills
    src = (
        "v0 = 1\nv1 = 2\nv2 = 3\nv3 = 4\nv4 = 5\n"
        "v5 = 6\nv6 = 7\nv7 = 8\nv8 = 9\nv9 = 10\n"
        "total = v0 + v1 + v2 + v3 + v4 + v5 + v6 + v7 + v8 + v9\n"
        "print(total)\n"
        "exit(total)\n"
    )
    layers = compile_all_layers(src, filename="spill_top.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="spill_top")

    assert proc.returncode == interp_rc == 55
    assert proc.stdout.decode() == interp_out == "55\n"
    # Byte-for-byte match against GNU as oracle
    custom = b"".join(bytes.fromhex(i["bytes"]) for i in layers["core0"]["instructions"])
    assert custom == assemble_text_bytes(core1_to_gas(layers["core1"]))


def test_stack_spilling_inside_function_preserves_caller_regs(run_elf):
    src = (
        "fn sum8(a, b) {\n"
        "  x1 = a + 1\n"
        "  x2 = a + 2\n"
        "  x3 = a + 3\n"
        "  x4 = b + 1\n"
        "  x5 = b + 2\n"
        "  x6 = b + 3\n"
        "  return a + b + x1 + x2 + x3 + x4 + x5 + x6\n"
        "}\n"
        "k = 10\n"
        "r = sum8(2, 3) + k\n"
        "exit(r)\n"
    )
    layers = compile_all_layers(src, filename="spill_fn.core")
    interp_rc, _ = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="spill_fn")
    assert proc.returncode == interp_rc == 42


def test_explicit_aos_vs_soa_table_layouts(run_elf):
    src = (
        "table sensors[8] @layout(AoS) {\n"
        "  temp: i64\n"
        "  limit: i64\n"
        "}\n"
        "i = 0\n"
        "loop i < 8 {\n"
        "  sensors.temp[i] = i * 10\n"
        "  sensors.limit[i] = 35\n"
        "  i = i + 1\n"
        "}\n"
        "alarms = sensors.count(temp > limit)\n"
        "exit(alarms)\n"
    )
    layers = compile_all_layers(src, filename="aos.core")
    assert layers["core2"]["body"][0]["layout"] == "AoS"

    # xray must explicitly report SIMD REJECTED for AoS layout!
    xray_out = render_xray_all(layers)
    assert "[SIMD Diagnostics]" in xray_out
    assert "REJECTED" in xray_out
    assert "AoS" in xray_out

    # Both interpreter and native ELF64 must produce exact same result (i in 4..7 -> 4)
    interp_rc, _ = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="aos")
    assert proc.returncode == interp_rc == 4

    # Byte-for-byte match against GNU as oracle
    custom = b"".join(bytes.fromhex(i["bytes"]) for i in layers["core0"]["instructions"])
    assert custom == assemble_text_bytes(core1_to_gas(layers["core1"]))
