"""Differential tests: custom Python x86-64 encoder vs GNU `as` oracle."""

from __future__ import annotations

import shutil

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gas_oracle import assemble_text_bytes, core1_to_gas
from strata.pipeline import compile_all_layers


@pytest.mark.skipif(
    shutil.which("as") is None or shutil.which("objcopy") is None,
    reason="GNU binutils (as/objcopy) not available",
)
@pytest.mark.parametrize("code", [0, 1, 42, 127, 255, 100000, -1])
def test_custom_encoder_bytes_match_gnu_as_oracle(code: int):
    layers = compile_all_layers(f"exit({code})\n", filename="oracle.core")

    custom_bytes = b"".join(
        bytes.fromhex(inst["bytes"]) for inst in layers["core0"]["instructions"]
    )
    gas_src = core1_to_gas(layers["core1"])
    oracle_bytes = assemble_text_bytes(gas_src)

    assert custom_bytes == oracle_bytes


@pytest.mark.skipif(
    shutil.which("as") is None or shutil.which("objcopy") is None,
    reason="GNU binutils (as/objcopy) not available",
)
@pytest.mark.parametrize(
    "src",
    [
        'print("Hello, STRATA!")\n',
        'print("First")\nprint("Second")\nexit(5)\n',
    ],
)
def test_custom_encoder_with_rodata_matches_gnu_as_oracle(src: str):
    layers = compile_all_layers(src, filename="oracle_print.core")
    core0 = layers["core0"]

    custom_text = b"".join(bytes.fromhex(inst["bytes"]) for inst in core0["instructions"])
    custom_rodata = b"".join(bytes.fromhex(entry["bytes"]) for entry in core0.get("rodata", []))
    gas_src = core1_to_gas(layers["core1"])
    oracle_bytes = assemble_text_bytes(gas_src)

    assert custom_text + custom_rodata == oracle_bytes


@pytest.mark.skipif(
    shutil.which("as") is None or shutil.which("objcopy") is None,
    reason="GNU binutils (as/objcopy) not available",
)
@pytest.mark.parametrize(
    "src",
    [
        "x = 2 + 3 * 4\nexit(x)\n",
        "a = (10 + 5) * 4\nb = a / 3 - 7\nc = -b + 20\nexit(c)\n",
        "a = 0\nb = 1\ni = 0\nloop i < 10 {\n  next = a + b\n  a = b\n  b = next\n  i = i + 1\n}\nexit(a)\n",
        "x = 5\nif x == 5 {\n  x = 10\n} else {\n  x = 20\n}\nexit(x)\n",
        "fn add(a, b) {\n  return a + b\n}\nexit(add(19, 23))\n",
        "fn fact(n) {\n  if n <= 1 {\n    return 1\n  }\n  return n * fact(n - 1)\n}\nexit(fact(5))\n",
        "@arch(x86_64)\ncore1 fn fast_add(a: i64, b: i64) -> i64 clobbers(rax) {\n  rax = rdi\n  rax += rsi\n  ret\n}\nexit(fast_add(17, 25))\n",
        "table s[10] {\n  temp: i64\n  limit: i64\n}\ns.temp[0] = 42\ns.limit[0] = 10\nexit(s.temp[0] - s.limit[0])\n",
        "table s[19] {\n  temp: i64\n  limit: i64\n}\nexit(s.count(temp > limit))\n",
        "table s[11] {\n  v: i64\n}\nexit(s.sum(v))\n",
        "print(-42)\n",
        "x = 2\nif x > 0 and x < 5 or x == 9 {\n  x = 1\n} else if x == 20 {\n  x = 2\n}\nmatch x {\n  case 1 { exit(10) }\n  else { exit(20) }\n}\n",
        "x: f64 = 1.5\ny: f64 = 2.5\nz: f64 = (x + y) * 2.0 - 1.0 / 2.0\nif z > 7.0 { exit(1) } else { exit(0) }\n",
    ],
)
def test_custom_encoder_arithmetic_matches_gnu_as_oracle(src: str):
    layers = compile_all_layers(src, filename="oracle_arith.core")
    core0 = layers["core0"]

    custom_text = b"".join(bytes.fromhex(inst["bytes"]) for inst in core0["instructions"])
    custom_rodata = b"".join(bytes.fromhex(entry["bytes"]) for entry in core0.get("rodata", []))
    gas_src = core1_to_gas(layers["core1"])
    oracle_bytes = assemble_text_bytes(gas_src)

    assert custom_text + custom_rodata == oracle_bytes
