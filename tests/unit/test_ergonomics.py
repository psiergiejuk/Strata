from __future__ import annotations

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_char_literals_const_and_compound_assign(run_elf):
    src = (
        "const BASE = 10\n"
        "const NL = '\\n'\n"
        "const LETTER_A = 'a'\n"
        "fn add_base(x: i64) -> i64 {\n"
        "  x += BASE\n"
        "  x *= 2\n"
        "  x -= 4\n"
        "  return x\n"
        "}\n"
        "table acc[4] {\n"
        "  v: i64\n"
        "}\n"
        "acc.v[0] = 5\n"
        "acc.v[0] += 7\n"
        "r = add_base(3)\n"
        "print(LETTER_A)\n"
        "print(NL)\n"
        "print(r)\n"
        "print(acc.v[0])\n"
        "exit(r + acc.v[0])\n"
    )
    layers = compile_all_layers(src, filename="ergo.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="ergo")

    # add_base(3) = ((3 + 10) * 2) - 4 = 22; acc.v[0] = 12; exit = 34
    assert proc.returncode == interp_rc == 34
    assert proc.stdout.decode() == interp_out == "97\n10\n22\n12\n"

    # Byte-for-byte match against GNU as oracle
    core0 = layers["core0"]
    custom_text = b"".join(bytes.fromhex(i["bytes"]) for i in core0["instructions"])
    custom_ro = b"".join(bytes.fromhex(e["bytes"]) for e in core0.get("rodata", []))
    assert custom_text + custom_ro == assemble_text_bytes(core1_to_gas(layers["core1"]))


def test_function_with_eight_parameters(run_elf):
    src = (
        "fn sum8(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64, g: i64, h: i64) -> i64 {\n"
        "  return a + b + c + d + e + f + g * 10 + h * 100\n"
        "}\n"
        "res = sum8(1, 2, 3, 4, 5, 6, 7, 8)\n"
        "print(res)\n"
        "exit(res & 0xFF)\n"
    )
    layers = compile_all_layers(src, filename="sum8.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="sum8")

    # 1+2+3+4+5+6 + 70 + 800 = 891; 891 & 0xFF = 123
    assert proc.returncode == interp_rc == 123
    assert proc.stdout.decode() == interp_out == "891\n"
