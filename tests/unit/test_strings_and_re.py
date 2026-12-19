from __future__ import annotations

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.backend.gas_oracle import assemble_text_bytes, core1_to_gas
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_string_variables_len_indexing_print_and_equality(run_elf):
    src = (
        's = "STRATA"\n'
        't = "STRATA"\n'
        'u = "OTHER"\n'
        "print(s)\n"
        "print(s.len)\n"
        "print(s[0])\n"
        "print(s[5])\n"
        "r = 0\n"
        "if s == t { r = r + 10 }\n"
        "if s != u { r = r + 20 }\n"
        "if s == u { r = r + 100 }\n"
        "exit(r + s.len)\n"
    )
    layers = compile_all_layers(src, filename="str_ops.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="str_ops")

    # 'S' = 83, 'A' = 65; r = 30, s.len = 6 -> exit 36
    assert proc.returncode == interp_rc == 36
    assert proc.stdout.decode() == interp_out == "STRATA\n6\n83\n65\n"

    # Byte-for-byte match against GNU as oracle
    core0 = layers["core0"]
    custom_text = b"".join(bytes.fromhex(i["bytes"]) for i in core0["instructions"])
    custom_ro = b"".join(bytes.fromhex(e["bytes"]) for e in core0.get("rodata", []))
    assert custom_text + custom_ro == assemble_text_bytes(core1_to_gas(layers["core1"]))


def test_passing_slice_u8_to_function(run_elf):
    src = (
        "fn count_a(s: []u8) -> i64 {\n"
        "  c = 0\n"
        "  i = 0\n"
        "  loop i < s.len {\n"
        "    if s[i] == 65 {\n"
        "      c = c + 1\n"
        "    }\n"
        "    i = i + 1\n"
        "  }\n"
        "  return c\n"
        "}\n"
        'word = "STRATA_ABBA"\n'
        "exit(count_a(word))\n"
    )
    layers = compile_all_layers(src, filename="str_fn.core")
    interp_rc, _ = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="str_fn")
    assert proc.returncode == interp_rc == 4


@pytest.mark.parametrize(
    ("pattern", "text", "expected_match", "expected_search"),
    [
        ("hello", "hello world", 1, 0),
        ("world", "hello world", 0, 6),
        ("^hello", "hello world", 1, 0),
        ("^world", "hello world", 0, -1),
        ("world$", "hello world", 0, 6),
        ("^hello.*world$", "hello STRATA world", 1, 0),
        ("a.c", "zzabczz", 0, 2),
        ("ab*c", "ac", 1, 0),
        ("ab+c", "ac", 0, -1),
        ("ab+c", "abbbc", 1, 0),
        ("ab?c", "ac", 1, 0),
        ("ab?c", "abc", 1, 0),
        ("ab?c", "abbc", 0, -1),
        (r"\\d+", "exit(42)", 0, 5),
        (r"^\\w+\\(\\d+\\)$", "exit(42)", 1, 0),
    ],
)
def test_std_re_match_and_search(run_elf, pattern: str, text: str, expected_match: int, expected_search: int):
    # Note: raw strings in STRATA double-escape backslashes
    pat_lit = pattern.replace("\\", "\\\\") if "\\\\" not in pattern else pattern
    src = (
        "import std.re\n"
        f'p = "{pat_lit}"\n'
        f't = "{text}"\n'
        "print(re.match(p, t))\n"
        "print(re.search(p, t))\n"
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="re_test.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="re_test")

    expected_out = f"{expected_match}\n{expected_search}\n"
    assert proc.returncode == interp_rc == 0
    assert proc.stdout.decode() == interp_out == expected_out
