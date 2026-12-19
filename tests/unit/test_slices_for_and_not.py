from __future__ import annotations

from strata.backend.elf64 import emit_from_core0
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_for_range_with_continue_and_not_conditions(run_elf):
    src = (
        "fn is_even(n: i64) -> i64 {\n"
        "  if (n & 1) == 0 { return 1 }\n"
        "  return 0\n"
        "}\n"
        "total = 0\n"
        "for i in 1..11 {\n"
        "  if is_even(i) {\n"
        "    continue\n"
        "  }\n"
        "  if not is_even(i) {\n"
        "    total += i\n"
        "  }\n"
        "}\n"
        'print("HTTP\\r\\nOK")\n'
        "print(total)\n"
        "exit(total)\n"
    )
    layers = compile_all_layers(src, filename="for_not.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="for_not")

    # 1 + 3 + 5 + 7 + 9 = 25
    assert proc.returncode == interp_rc == 25
    assert proc.stdout.decode() == interp_out == "HTTP\r\nOK\n25\n"


def test_slice_sub_and_returning_u8_slice_from_fn(run_elf):
    src = (
        "fn middle(s: []u8, a: i64, b: i64) -> []u8 {\n"
        "  sub = s[a..b]\n"
        "  return sub\n"
        "}\n"
        'word = "HELLO_STRATA_WORLD"\n'
        "part = middle(word, 6, 12)\n"
        "print(part)\n"
        "print(part.len)\n"
        "exit(part.len)\n"
    )
    layers = compile_all_layers(src, filename="slice_ret.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="slice_ret")

    assert proc.returncode == interp_rc == 6
    assert proc.stdout.decode() == interp_out == "STRATA\n6\n"


def test_std_json_get_str_returns_slice(run_elf):
    src = (
        "import std.json\n"
        'doc = "{\\"lang\\": \\"STRATA\\", \\"ver\\": \\"0.3.0\\"}"\n'
        'k1 = "lang"\n'
        'k2 = "ver"\n'
        "name = json.get_str(doc, k1)\n"
        "ver = json.get_str(doc, k2)\n"
        "print(name)\n"
        "print(ver)\n"
        "exit(name.len + ver.len)\n"
    )
    layers = compile_all_layers(src, filename="json_str.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="json_str")

    assert proc.returncode == interp_rc == 11
    assert proc.stdout.decode() == interp_out == "STRATA\n0.3.0\n"
