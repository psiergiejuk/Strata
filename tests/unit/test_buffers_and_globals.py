from __future__ import annotations

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_mutable_buf_and_global_tables_in_functions(run_elf):
    src = (
        "buf code[256]\n"
        "table tokens[64] {\n"
        "  kind: i64\n"
        "  val: i64\n"
        "}\n"
        "fn emit_elf_magic() -> i64 {\n"
        "  code[0] = 0x7F\n"
        "  code[1] = 0x45\n"
        "  code[2] = 0x4C\n"
        "  code[3] = 0x46\n"
        "  return 4\n"
        "}\n"
        "fn record_token(idx: i64, k: i64, v: i64) -> i64 {\n"
        "  tokens.kind[idx] = k\n"
        "  tokens.val[idx] = v\n"
        "  return idx + 1\n"
        "}\n"
        "fn sum_magic() -> i64 {\n"
        "  return code[0] + code[1] + code[2] + code[3]\n"
        "}\n"
        "n = emit_elf_magic()\n"
        "c = record_token(0, 1, 42)\n"
        "c = record_token(c, 2, 100)\n"
        "print(code.len)\n"
        "print(code[0])\n"
        "print(code[3])\n"
        "print(tokens.val[0])\n"
        "print(tokens.val[1])\n"
        "exit(n + c + tokens.kind[1])\n"
    )
    layers = compile_all_layers(src, filename="buf_globals.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="buf_globals")

    # n=4, c=2, tokens.kind[1]=2 -> exit 8
    # code.len=256, code[0]=127, code[3]=70, tokens.val[0]=42, tokens.val[1]=100
    assert proc.returncode == interp_rc == 8
    assert proc.stdout.decode() == interp_out == "256\n127\n70\n42\n100\n"

    # Byte-for-byte match against GNU as oracle
    core0 = layers["core0"]
    custom_text = b"".join(bytes.fromhex(i["bytes"]) for i in core0["instructions"])
    custom_ro = b"".join(bytes.fromhex(e["bytes"]) for e in core0.get("rodata", []))
    assert custom_text + custom_ro == assemble_text_bytes(core1_to_gas(layers["core1"]))
