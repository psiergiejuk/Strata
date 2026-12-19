from __future__ import annotations

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_bitwise_ops_and_hex_literals(run_elf):
    src = (
        "a = 0x1234\n"
        "lo = a & 0xFF\n"
        "hi = (a >> 8) & 0xFF\n"
        "rebuilt = (hi << 8) | lo\n"
        "x = 0xAA ^ 0x55\n"
        "shift = 4\n"
        "v = (1 << shift) | 3\n"
        "print(lo)\n"
        "print(hi)\n"
        "print(rebuilt)\n"
        "print(x)\n"
        "print(v)\n"
        "exit(v)\n"
    )
    layers = compile_all_layers(src, filename="bitwise.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="bitwise")

    # lo = 0x34 = 52, hi = 0x12 = 18, rebuilt = 4660, x = 0xFF = 255, v = 19
    assert proc.returncode == interp_rc == 19
    assert proc.stdout.decode() == interp_out == "52\n18\n4660\n255\n19\n"

    # Byte-for-byte match against GNU as oracle
    core0 = layers["core0"]
    custom_text = b"".join(bytes.fromhex(i["bytes"]) for i in core0["instructions"])
    custom_ro = b"".join(bytes.fromhex(e["bytes"]) for e in core0.get("rodata", []))
    assert custom_text + custom_ro == assemble_text_bytes(core1_to_gas(layers["core1"]))


def test_break_and_continue_in_loops(run_elf):
    src = (
        "fn sum_odd_until_10() -> i64 {\n"
        "  i = 0\n"
        "  total = 0\n"
        "  loop i < 100 {\n"
        "    i = i + 1\n"
        "    if (i & 1) == 0 {\n"
        "      continue\n"
        "    }\n"
        "    if i > 10 {\n"
        "      break\n"
        "    }\n"
        "    total = total + i\n"
        "  }\n"
        "  return total\n"
        "}\n"
        "s = sum_odd_until_10()\n"
        "# Nested loop break only exits inner loop\n"
        "outer = 0\n"
        "hits = 0\n"
        "loop outer < 4 {\n"
        "  inner = 0\n"
        "  loop inner < 10 {\n"
        "    if inner == 3 {\n"
        "      break\n"
        "    }\n"
        "    hits = hits + 1\n"
        "    inner = inner + 1\n"
        "  }\n"
        "  outer = outer + 1\n"
        "}\n"
        "print(s)\n"
        "print(hits)\n"
        "exit(s + hits)\n"
    )
    layers = compile_all_layers(src, filename="loop_ctrl.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="loop_ctrl")

    # 1 + 3 + 5 + 7 + 9 = 25; hits = 4 * 3 = 12; exit = 37
    assert proc.returncode == interp_rc == 37
    assert proc.stdout.decode() == interp_out == "25\n12\n"
