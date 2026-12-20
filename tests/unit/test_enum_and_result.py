from __future__ import annotations

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.ir.span import TypeCheckError
from strata.pipeline import compile_all_layers


def test_enum_and_result_ok_and_err_match(run_elf):
    src = (
        "enum MathErr {\n"
        "  DivZero\n"
        "  Negative\n"
        "}\n"
        "fn safe_div(a: i64, b: i64) -> Result<i64, MathErr> {\n"
        "  if b == 0 {\n"
        "    return Err(MathErr.DivZero)\n"
        "  }\n"
        "  if a < 0 {\n"
        "    return Err(MathErr.Negative)\n"
        "  }\n"
        "  return Ok(a / b)\n"
        "}\n"
        "out = 0\n"
        "match safe_div(84, 2) {\n"
        "  Ok(v) {\n"
        "    out += v\n"
        "  }\n"
        "  Err(e) {\n"
        "    out += 100\n"
        "  }\n"
        "}\n"
        "match safe_div(-5, 1) {\n"
        "  Ok(v) {\n"
        "    out += 100\n"
        "  }\n"
        "  Err(e) {\n"
        "    out += e\n"
        "  }\n"
        "}\n"
        "exit(out)\n"
    )
    layers = compile_all_layers(src, filename="res_match.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="res_match")
    # 42 + MathErr.Negative (1) = 43
    assert proc.returncode == 43


def test_result_try_propagation_operator(run_elf):
    src = (
        "enum AppErr {\n"
        "  BadInput\n"
        "  TooSmall\n"
        "}\n"
        "fn step1(x: i64) -> Result<i64, AppErr> {\n"
        "  if x == 0 {\n"
        "    return Err(AppErr.BadInput)\n"
        "  }\n"
        "  return Ok(x * 10)\n"
        "}\n"
        "fn step2(x: i64) -> Result<i64, AppErr> {\n"
        "  v = step1(x)?\n"
        "  if v < 20 {\n"
        "    return Err(AppErr.TooSmall)\n"
        "  }\n"
        "  return Ok(v + 5)\n"
        "}\n"
        "res = 0\n"
        "match step2(3) {\n"
        "  Ok(v) {\n"
        "    res += v\n"
        "  }\n"
        "  Err(e) {\n"
        "    res += 100\n"
        "  }\n"
        "}\n"
        "match step2(0) {\n"
        "  Ok(v) {\n"
        "    res += 100\n"
        "  }\n"
        "  Err(e) {\n"
        "    res += e + 1\n"
        "  }\n"
        "}\n"
        "match step2(1) {\n"
        "  Ok(v) {\n"
        "    res += 100\n"
        "  }\n"
        "  Err(e) {\n"
        "    res += e + 10\n"
        "  }\n"
        "}\n"
        "exit(res)\n"
    )
    layers = compile_all_layers(src, filename="res_try.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="res_try")
    # step2(3) -> Ok(35); step2(0) -> Err(0) (+1); step2(1) -> Err(1) (+11) => 47
    assert proc.returncode == 47


def test_result_must_use_rejects_ignored_call():
    src = (
        "enum E { Fail }\n"
        "fn risky() -> Result<i64, E> {\n"
        "  return Err(E.Fail)\n"
        "}\n"
        "risky()\n"
        "exit(0)\n"
    )
    with pytest.raises(TypeCheckError, match="must be handled"):
        compile_all_layers(src, filename="must_use.core")


def test_try_operator_outside_result_fn_rejected():
    src = (
        "enum E { Fail }\n"
        "fn risky() -> Result<i64, E> {\n"
        "  return Err(E.Fail)\n"
        "}\n"
        "fn plain() -> i64 {\n"
        "  x = risky()?\n"
        "  return x\n"
        "}\n"
        "exit(plain())\n"
    )
    with pytest.raises(TypeCheckError, match="Result"):
        compile_all_layers(src, filename="bad_try.core")


def test_xray_error_flow_and_debug_error_return_trace(run_elf):
    from strata.xray.printer import render_xray_all

    src = (
        "enum AppErr {\n"
        "  BadInput\n"
        "}\n"
        "fn step1(x: i64) -> Result<i64, AppErr> {\n"
        "  if x == 0 {\n"
        "    return Err(AppErr.BadInput)\n"
        "  }\n"
        "  return Ok(x)\n"
        "}\n"
        "fn step2(x: i64) -> Result<i64, AppErr> {\n"
        "  v = step1(x)?\n"
        "  return Ok(v + 1)\n"
        "}\n"
        "match step2(0) {\n"
        "  Ok(v) { exit(v) }\n"
        "  Err(e) { exit(e + 7) }\n"
        "}\n"
    )
    # 1) Production build: 0 bytes of trace on stderr, xray shows static Error Flow
    prod_layers = compile_all_layers(src, filename="trace_demo.core", debug=False)
    xray_out = render_xray_all(prod_layers)
    assert "[Error Flow Diagnostics]" in xray_out
    assert "fn step1 -> Result<i64,AppErr> | ABI: (rax=val/err, rdx=tag) | 0 B heap, 0 .eh_frame" in xray_out
    assert "propagates via '?' from step1()" in xray_out
    assert "handled boundary: match step2()" in xray_out

    prod_proc = run_elf(emit_from_core0(prod_layers["core0"]), name="trace_prod")
    assert prod_proc.returncode == 7
    assert prod_proc.stderr == b""

    # 2) Debug (-g) build: emits full chronological Error Return Trace on stderr
    dbg_layers = compile_all_layers(src, filename="trace_demo.core", debug=True)
    dbg_proc = run_elf(emit_from_core0(dbg_layers["core0"], debug=True), name="trace_dbg")
    assert dbg_proc.returncode == 7
    stderr_txt = dbg_proc.stderr.decode()
    assert "[trace] Err(...) at trace_demo.core:6 in fn step1" in stderr_txt
    assert "[trace] propagated via '?' at trace_demo.core:11 in fn step2" in stderr_txt
