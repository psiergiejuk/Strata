from __future__ import annotations

from strata.backend.elf64 import emit_from_core0
from strata.interp.core2_interp import exec_core2
from strata.pipeline import compile_all_layers


def test_struct_sroa_fields_and_function_params(run_elf):
    src = (
        "struct Point {\n"
        "  x: i64\n"
        "  y: i64\n"
        "}\n"
        "fn manhattan(p: Point) -> i64 {\n"
        "  return p.x + p.y\n"
        "}\n"
        "p = Point(10, 27)\n"
        "p.x += 5\n"
        "d = manhattan(p)\n"
        "print(p.x)\n"
        "print(p.y)\n"
        "print(d)\n"
        "exit(d)\n"
    )
    layers = compile_all_layers(src, filename="struct_demo.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="struct_demo")

    # p.x = 15, p.y = 27, d = 42
    assert proc.returncode == interp_rc == 42
    assert proc.stdout.decode() == interp_out == "15\n27\n42\n"


def test_std_json_pure_strata_parser(run_elf):
    src = (
        "import std.json\n"
        'doc = "{\\"port\\": 8080, \\"workers\\": 4, \\"offset\\": -12}"\n'
        'k1 = "port"\n'
        'k2 = "workers"\n'
        'k3 = "offset"\n'
        'k4 = "missing"\n'
        "p = json.get_int(doc, k1)\n"
        "w = json.get_int(doc, k2)\n"
        "off = json.get_int(doc, k3)\n"
        "has1 = json.has_key(doc, k1)\n"
        "has4 = json.has_key(doc, k4)\n"
        "print(p)\n"
        "print(w)\n"
        "print(off)\n"
        "print(has1)\n"
        "print(has4)\n"
        "exit(w + has1 + has4)\n"
    )
    layers = compile_all_layers(src, filename="json_demo.core")
    interp_rc, interp_out = exec_core2(layers["core2"])
    proc = run_elf(emit_from_core0(layers["core0"]), name="json_demo")

    assert proc.returncode == interp_rc == 5
    assert proc.stdout.decode() == interp_out == "8080\n4\n-12\n1\n0\n"
