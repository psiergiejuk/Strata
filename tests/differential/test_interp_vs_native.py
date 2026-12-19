"""Differential tests: Core 2 reference interpreter vs compiled native ELF64."""

from __future__ import annotations

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.interp.core2_interp import exec_core2, run_core2
from strata.pipeline import compile_all_layers


@pytest.mark.parametrize("code", [0, 1, 42, 127, 255, 256, 300, -1])
def test_core2_interpreter_matches_native_elf64(run_elf, code: int):
    src = f"exit({code})\n"
    layers = compile_all_layers(src, filename=f"exit_{code}.core")

    interp_rc = run_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name=f"exit_{code & 0xFF}")

    assert interp_rc == native_proc.returncode == (code & 0xFF)
    assert native_proc.stdout == b""
    assert native_proc.stderr == b""


@pytest.mark.parametrize(
    "src",
    [
        'print("Hello, STRATA!")\n',
        'print("")\n',
        'print("A")\nprint("B")\nexit(9)\n',
        'print("UTF-8: zażółć gęślą jaźń")\n',
    ],
)
def test_core2_interpreter_matches_native_stdout_and_exit(run_elf, src: str):
    layers = compile_all_layers(src, filename="diff_print.core")

    interp_rc, interp_out = exec_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name="diff_print")

    assert interp_rc == native_proc.returncode
    assert interp_out.encode("utf-8") == native_proc.stdout
    assert native_proc.stderr == b""


@pytest.mark.parametrize(
    "src",
    [
        "x = 2 + 3 * 4\nexit(x)\n",
        "x = (2 + 3) * 4\nexit(x)\n",
        "a = 100\nb = a / 7\nc = a - b * 7\nexit(c)\n",
        "a = -17\nb = a / 5\nexit(b + 10)\n",
        'a = 10\nb = a * 2 + 5\nprint("done")\nexit(b)\n',
        "v0 = 1\nv1 = v0 + 2\nv2 = v1 + 3\nv3 = v2 + 4\nv4 = v3 + 5\nv5 = v4 + 6\nexit(v5)\n",
    ],
)
def test_core2_interpreter_matches_native_for_variables_and_arithmetic(run_elf, src: str):
    layers = compile_all_layers(src, filename="diff_arith.core")

    interp_rc, interp_out = exec_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name="diff_arith")

    assert interp_rc == native_proc.returncode
    assert interp_out.encode("utf-8") == native_proc.stdout
    assert native_proc.stderr == b""


@pytest.mark.parametrize(
    "src",
    [
        "a = 0\nb = 1\ni = 0\nloop i < 10 {\n  next = a + b\n  a = b\n  b = next\n  i = i + 1\n}\nexit(a)\n",
        "s = 0\ni = 1\nloop i <= 10 {\n  s = s + i\n  i = i + 1\n}\nexit(s)\n",
        "x = 5\nr = 0\nif x == 5 { r = r + 1 }\nif x != 4 { r = r + 2 }\nif x > 3 { r = r + 4 }\nif x >= 5 { r = r + 8 }\nif x < 2 { r = r + 16 } else { r = r + 32 }\nif x <= 5 { r = r + 64 }\nexit(r)\n",
        'i = 0\nloop i < 3 {\n  print("tick")\n  i = i + 1\n}\nexit(i)\n',
        "total = 0\ni = 0\nloop i < 4 {\n  j = 0\n  loop j < 5 {\n    total = total + 1\n    j = j + 1\n  }\n  i = i + 1\n}\nexit(total)\n",
    ],
)
def test_core2_interpreter_matches_native_for_control_flow(run_elf, src: str):
    layers = compile_all_layers(src, filename="diff_flow.core")

    interp_rc, interp_out = exec_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name="diff_flow")

    assert interp_rc == native_proc.returncode
    assert interp_out.encode("utf-8") == native_proc.stdout
    assert native_proc.stderr == b""


@pytest.mark.parametrize(
    "src",
    [
        "fn add(a, b) {\n  return a + b\n}\nexit(add(19, 23))\n",
        "fn add(a, b) {\n  return a + b\n}\nfn mul(a, b) {\n  return a * b\n}\nexit(add(mul(3, 4), mul(5, 6)))\n",
        "fn fact(n) {\n  if n <= 1 {\n    return 1\n  }\n  return n * fact(n - 1)\n}\nexit(fact(5))\n",
        "fn fib(n) {\n  if n <= 1 {\n    return n\n  }\n  return fib(n - 1) + fib(n - 2)\n}\nexit(fib(10))\n",
    ],
)
def test_core2_interpreter_matches_native_for_functions_and_recursion(run_elf, src: str):
    layers = compile_all_layers(src, filename="diff_fn.core")

    interp_rc, interp_out = exec_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name="diff_fn")

    assert interp_rc == native_proc.returncode
    assert interp_out.encode("utf-8") == native_proc.stdout
    assert native_proc.stderr == b""


@pytest.mark.parametrize(
    "src",
    [
        "table s[100] {\n  temp: i64\n  limit: i64\n}\ni = 0\nloop i < 100 {\n  s.temp[i] = i * 2\n  s.limit[i] = 150\n  i = i + 1\n}\nalarms = 0\ni = 0\nloop i < 100 {\n  if s.temp[i] > s.limit[i] {\n    alarms = alarms + 1\n  }\n  i = i + 1\n}\nexit(alarms)\n",
        "@no_alloc\nfn check(t: i64, l: i64) -> i64 {\n  if t > l {\n    return 1\n  }\n  return 0\n}\ntable t[10] {\n  a: i64\n  b: i64\n}\ni = 0\nloop i < 10 {\n  t.a[i] = i * 3\n  t.b[i] = 12\n  i = i + 1\n}\ns = 0\ni = 0\nloop i < 10 {\n  s = s + check(t.a[i], t.b[i])\n  i = i + 1\n}\nexit(s)\n",
        "table s[16] {\n  temp: i64\n  limit: i64\n}\ni = 0\nloop i < 16 {\n  s.temp[i] = i * 2\n  s.limit[i] = 15\n  i = i + 1\n}\nexit(s.count(temp > limit))\n",
        "table s[19] {\n  temp: i64\n  limit: i64\n}\ni = 0\nloop i < 19 {\n  s.temp[i] = i\n  s.limit[i] = 10\n  i = i + 1\n}\nexit(s.count(temp < limit))\n",
        "table s[11] {\n  a: i64\n  b: i64\n}\ni = 0\nloop i < 11 {\n  s.a[i] = i\n  s.b[i] = 5\n  i = i + 1\n}\nexit(s.count(a == b))\n",
        "table s[3] {\n  a: i64\n  b: i64\n}\ns.a[0] = 10\ns.b[0] = 5\ns.a[1] = 2\ns.b[1] = 5\ns.a[2] = 9\ns.b[2] = 5\nexit(s.count(a > b))\n",
        "table s[11] {\n  v: i64\n}\ni = 0\nloop i < 11 {\n  s.v[i] = i\n  i = i + 1\n}\nexit(s.sum(v))\n",
    ],
)
def test_core2_interpreter_matches_native_for_soa_tables(run_elf, src: str):
    layers = compile_all_layers(src, filename="diff_soa.core")

    interp_rc, interp_out = exec_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name="diff_soa")

    assert interp_rc == native_proc.returncode
    assert interp_out.encode("utf-8") == native_proc.stdout
    assert native_proc.stderr == b""


@pytest.mark.parametrize(
    "src",
    [
        "print(0)\n",
        "print(42)\n",
        "print(-123456789)\n",
        "x = 2 + 3 * 4\nprint(x)\nprint(x * 100000)\n",
        "table s[100] {\n  t: i64\n  l: i64\n}\ni = 0\nloop i < 100 {\n  s.t[i] = i * 2\n  s.l[i] = 150\n  i = i + 1\n}\nprint(s.count(t > l))\n",
    ],
)
def test_core2_interpreter_matches_native_for_print_i64(run_elf, src: str):
    layers = compile_all_layers(src, filename="diff_print_i64.core")

    interp_rc, interp_out = exec_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name="diff_print_i64")

    assert interp_rc == native_proc.returncode
    assert interp_out.encode("utf-8") == native_proc.stdout
    assert native_proc.stderr == b""


@pytest.mark.parametrize(
    "src",
    [
        "x = 2\nr = 0\nif x == 1 {\n  r = 10\n} else if x == 2 {\n  r = 20\n} else if x == 3 {\n  r = 30\n} else {\n  r = 40\n}\nexit(r)\n",
        "a = 1\nt = 200\nl = 150\nr = 0\nif a != 0 and t > l {\n  r = r + 10\n}\nif a == 0 or t > l {\n  r = r + 5\n}\nif a == 0 and t > l {\n  r = r + 100\n}\nexit(r)\n",
        "fn classify(v) {\n  match v {\n    case 1 { return 11 }\n    case 2 { return 22 }\n    case 3 { return 33 }\n    else { return 99 }\n  }\n}\nexit(classify(2) + classify(7))\n",
        "i = 0\ns = 0\nloop i < 20 and s < 15 {\n  s = s + i\n  i = i + 1\n}\nexit(s)\n",
    ],
)
def test_core2_interpreter_matches_native_for_else_if_bool_ops_and_match(run_elf, src: str):
    layers = compile_all_layers(src, filename="diff_ctrl.core")

    interp_rc, interp_out = exec_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name="diff_ctrl")

    assert interp_rc == native_proc.returncode
    assert interp_out.encode("utf-8") == native_proc.stdout
    assert native_proc.stderr == b""


@pytest.mark.parametrize(
    "src",
    [
        # Fixed-size integer annotations & bool variables
        "a: u8 = 10\nb: u32 = 32\nok: bool = true\nno: bool = false\nr: i32 = 0\nif ok and a < b { r = a + b }\nif no { r = 99 }\nexit(r)\n",
        # f64 SSE2 arithmetic & comparisons
        "x: f64 = 1.5\ny: f64 = 2.25\nz: f64 = (x + y) * 4.0 / 3.0\nr = 0\nif z > 4.9 and z < 5.1 { r = 42 }\nexit(r)\n",
        # PDF-style SoA sensor table with f64 + u8 + bool
        "flag: bool = true\ntable s[4] {\n  temp: f64\n  limit: f64\n  active: u8\n}\ns.temp[0] = 36.5\ns.limit[0] = 38.0\ns.active[0] = 1\ns.temp[1] = 39.2\ns.limit[1] = 38.0\ns.active[1] = 1\ns.temp[2] = 41.0\ns.limit[2] = 38.0\ns.active[2] = 0\ns.temp[3] = 38.5\ns.limit[3] = 38.0\ns.active[3] = 1\nc = 0\ni = 0\nloop i < 4 {\n  if flag and s.active[i] != 0 and s.temp[i] > s.limit[i] {\n    c = c + 1\n  }\n  i = i + 1\n}\nexit(c)\n",
    ],
)
def test_core2_interpreter_matches_native_for_types_bool_and_f64(run_elf, src: str):
    layers = compile_all_layers(src, filename="diff_types.core")

    interp_rc, interp_out = exec_core2(layers["core2"])
    elf_bytes = emit_from_core0(layers["core0"])
    native_proc = run_elf(elf_bytes, name="diff_types")

    assert interp_rc == native_proc.returncode
    assert interp_out.encode("utf-8") == native_proc.stdout
    assert native_proc.stderr == b""
