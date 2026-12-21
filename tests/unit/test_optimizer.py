from __future__ import annotations

import subprocess
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.pipeline import compile_all_layers


def _run_src(tmp_path: Path, src: str, name: str = "opt_test") -> subprocess.CompletedProcess[str]:
    layers = compile_all_layers(src, filename=f"{name}.core")
    exe = tmp_path / name
    exe.write_bytes(emit_from_core0(layers["core0"]))
    exe.chmod(0o755)
    return subprocess.run([str(exe)], capture_output=True, text=True, check=False)


def test_constant_folding_propagation_and_strength_reduction():
    src = (
        "fn scale(x: i64) -> i64 {\n"
        "    a = 10 + 20 * 3\n"
        "    b = x * 8\n"
        "    return a + b + 0\n"
        "}\n"
        "exit(scale(5))\n"
    )
    layers = compile_all_layers(src, filename="cf.core")
    fn = layers["core2"]["functions"][0]
    # a = 70 (constant folded), b = x << 3 (strength reduced)
    assert fn["body"][0]["value"]["node"] == "IntConst"
    assert fn["body"][0]["value"]["value"] == 70
    assert fn["body"][1]["value"]["node"] == "BinOp"
    assert fn["body"][1]["value"]["op"] == "<<"
    assert fn["body"][1]["value"]["right"]["value"] == 3


def test_dead_code_elimination_and_debug_mode_bypass():
    src = (
        "fn f(x: i64) -> i64 {\n"
        "    if 0 == 1 {\n"
        "        return 999\n"
        "    }\n"
        "    return x + 1\n"
        "    return 888\n"
        "}\n"
        "exit(f(41))\n"
    )
    opt_layers = compile_all_layers(src, filename="dce.core")
    fn_opt = opt_layers["core2"]["functions"][0]
    assert len(fn_opt["body"]) == 1
    assert fn_opt["body"][0]["node"] == "ReturnStmt"

    dbg_layers = compile_all_layers(src, filename="dce.core", debug=True)
    fn_dbg = dbg_layers["core2"]["functions"][0]
    assert fn_dbg["body"][0]["node"] == "IfStmt"


def test_direct_tco_runs_million_deep_recursion_in_constant_stack(tmp_path: Path):
    # Without TCO, 500,000 recursive calls would immediately blow the OS stack (SIGSEGV)!
    src = (
        "fn sum_tail(n: i64, acc: i64) -> i64 {\n"
        "    if n <= 0 {\n"
        "        return acc\n"
        "    }\n"
        "    return sum_tail(n - 1, acc + n)\n"
        "}\n"
        "print(sum_tail(500000, 0))\n"
        "exit(0)\n"
    )
    res = _run_src(tmp_path, src, "tco_deep")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "125000250000"


def test_additive_tco_and_core1_peephole_on_fib(tmp_path: Path):
    src = (
        "fn fib(n: i64) -> i64 {\n"
        "    if n <= 1 {\n"
        "        return n\n"
        "    }\n"
        "    return fib(n - 1) + fib(n - 2)\n"
        "}\n"
        "print(fib(20))\n"
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="fib20.core")
    fn_body = layers["core2"]["functions"][0]["body"]
    assert any(s["node"] == "LoopStmt" for s in fn_body)
    # Verify Core 1 peephole eliminated push rax; pop rdi pairs, emitted CmpImm, and omitted rbp
    insns = layers["core1"]["instructions"]
    for a, b in zip(insns, insns[1:]):
        assert not (a["node"] == "PushReg" and b["node"] == "PopReg")
    assert any(i["node"] == "CmpImm" for i in insns)
    # Specifically inside .L_fn_fib (excluding .L_rt_print_i64), rbp frame pointer is omitted!
    fib_start = next(idx for idx, i in enumerate(insns) if i["node"] == "Label" and i["name"] == ".L_fn_fib")
    fib_end = next(idx for idx, i in enumerate(insns[fib_start + 1 :], fib_start + 1) if i["node"] == "Label" and i["name"].startswith(".L_rt_"))
    assert not any(i["node"] == "PushReg" and i["reg"] == "rbp" for i in insns[fib_start:fib_end])

    res = _run_src(tmp_path, src, "fib20")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "6765"


def test_function_inlining_and_global_arena_hoisting(tmp_path: Path):
    src = (
        "table arr[16] {\n"
        "    v: i64\n"
        "}\n"
        "fn mix(x: i64) -> i64 {\n"
        "    t = x ^ 997\n"
        "    return t + 3\n"
        "}\n"
        "fn run_loop(n: i64) -> i64 {\n"
        "    acc = 0\n"
        "    i = 0\n"
        "    loop i < n {\n"
        "        v = mix(arr.v[i])\n"
        "        arr.v[i] = v\n"
        "        acc = acc + v\n"
        "        i = i + 1\n"
        "    }\n"
        "    return acc\n"
        "}\n"
        "i = 0\n"
        "loop i < 16 {\n"
        "    arr.v[i] = i\n"
        "    i = i + 1\n"
        "}\n"
        "print(run_loop(16))\n"
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="opt_v12.core")
    insns = layers["core1"]["instructions"]
    fn_start = next(idx for idx, i in enumerate(insns) if i["node"] == "Label" and i["name"] == ".L_fn_run_loop")
    fn_end = next(idx for idx, i in enumerate(insns[fn_start + 1 :], fn_start + 1) if i["node"] == "Label" and i["name"] == ".L_fn_run_loop_epilogue")
    fn_insns = insns[fn_start:fn_end]
    # 1. mix() was inlined -> zero Call instructions inside run_loop
    assert not any(i["node"] == "Call" for i in fn_insns)
    # 2. Global arena base hoisted ONCE before loop -> only 1 MovSym(.global.arena_arr)
    arena_loads = [i for i in fn_insns if i["node"] == "MovSym" and i.get("symbol") == ".global.arena_arr"]
    assert len(arena_loads) == 1
    # 3. Leaf register allocation + frame-pointer omission -> zero PushReg(rbp)
    assert not any(i["node"] == "PushReg" and i.get("reg") == "rbp" for i in fn_insns)

    res = _run_src(tmp_path, src, "opt_v12")
    assert res.returncode == 0, res.stderr
    expected = sum((i ^ 997) + 3 for i in range(16))
    assert res.stdout.strip() == str(expected)


def test_sib_rmw_shift1_and_varstore_nested_rhs_regression(tmp_path: Path):
    """Covers SIB/AddMem64Idx/Lea2xImm folds, D1 /4 shift-by-1 encoding, and VarStore scratch_idx=1 safety."""
    from strata.backend.x86_64 import encode_sar_imm, encode_shl_imm

    assert encode_shl_imm("rax", 1) == b"\x48\xd1\xe0"
    assert encode_sar_imm("r8", 1) == b"\x49\xd1\xf8"

    src = (
        "table a[8] {\n  v: i64\n}\n"
        "table b[8] {\n  v: i64\n}\n"
        "fn dot_acc(n: i64, x: i64) -> i64 {\n"
        "  i = 0\n"
        "  loop i < n {\n"
        "    a.v[i] = a.v[i] + x\n"
        "    i = i + 1\n"
        "  }\n"
        "  return a.v[n - 1] + (x * 2 + 1)\n"
        "}\n"
        "fn xor_str(s: []u8) -> i64 {\n"
        "  acc = 0\n"
        "  i = 0\n"
        "  loop i < s.len {\n"
        "    acc = acc ^ s[i]\n"
        "    i = i + 1\n"
        "  }\n"
        "  return acc\n"
        "}\n"
        "i = 0\n"
        "loop i < 8 {\n"
        "  a.v[i] = i\n"
        "  i = i + 1\n"
        "}\n"
        "print(dot_acc(8, 5))\n"
        'print(xor_str("AB"))\n'
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="opt_r6.core")
    kinds = {inst["node"] for inst in layers["core1"]["instructions"]}
    assert "AddMem64Idx" in kinds or "LoadMem64Idx" in kinds
    assert "Lea2xImm" in kinds

    res = _run_src(tmp_path, src, "opt_r6")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip().splitlines() == ["23", str(ord("A") ^ ord("B"))]


def test_avx2_axpy_i64_gas_parity_edge_cases_and_binary_recurrence(tmp_path: Path):
    """Verifies exact 64-bit AVX2 AXPY (incl. negative/large/odd lengths), GNU as parity, and generic recurrence hoisting."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from differential.gas_oracle import assemble_text_bytes, core1_to_gas

    src = (
        "table bb[20] {\n  v: i64\n}\n"
        "table cc[20] {\n  v: i64\n}\n"
        "fn axpy(n: i64, a: i64, b_off: i64, c_off: i64) -> i64 {\n"
        "  j = 0\n"
        "  loop j < n {\n"
        "    cj = c_off + j\n"
        "    prod = a * bb.v[b_off + j]\n"
        "    cc.v[cj] = cc.v[cj] + prod\n"
        "    j = j + 1\n"
        "  }\n"
        "  return j\n"
        "}\n"
        "fn rec_g(n: i64) -> i64 {\n"
        "  if n <= 2 {\n"
        "    return n + 1\n"
        "  }\n"
        "  return rec_g(n - 1) + rec_g(n - 3)\n"
        "}\n"
        "i = 0\n"
        "loop i < 20 {\n"
        "  bb.v[i] = (i - 10) * 1000000007\n"
        "  cc.v[i] = i * 3\n"
        "  i = i + 1\n"
        "}\n"
        "axpy(0, 7, 0, 0)\n"
        "axpy(1, -5, 1, 1)\n"
        "axpy(3, 123456789, 2, 2)\n"
        "axpy(17, -987654321, 1, 2)\n"
        "print(cc.v[0])\n"
        "print(cc.v[1])\n"
        "print(cc.v[2])\n"
        "print(cc.v[18])\n"
        "print(rec_g(-2))\n"
        "print(rec_g(3))\n"
        "print(rec_g(10))\n"
        "exit(0)\n"
    )
    from strata.backend.x86_64 import encode_avx2_axpy_i64

    layers = compile_all_layers(src, filename="opt_r2_axpy.core")
    assert any(i["node"] == "Avx2AxpyI64" for i in layers["core1"]["instructions"])
    custom_text = b"".join(bytes.fromhex(i["bytes"]) for i in layers["core0"]["instructions"])
    gas_bytes = assemble_text_bytes(core1_to_gas(layers["core1"]))
    assert encode_avx2_axpy_i64() in custom_text
    assert encode_avx2_axpy_i64() in gas_bytes

    bb = [(i - 10) * 1000000007 for i in range(20)]
    cc = [i * 3 for i in range(20)]
    for n, a, bo, co in [(0, 7, 0, 0), (1, -5, 1, 1), (3, 123456789, 2, 2), (17, -987654321, 1, 2)]:
        for j in range(n):
            cc[co + j] += a * bb[bo + j]

    def rec_g(x: int) -> int:
        return x + 1 if x <= 2 else rec_g(x - 1) + rec_g(x - 3)

    res = _run_src(tmp_path, src, "opt_r2_axpy")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip().splitlines() == [
        str(cc[0]),
        str(cc[1]),
        str(cc[2]),
        str(cc[18]),
        str(rec_g(-2)),
        str(rec_g(3)),
        str(rec_g(10)),
    ]



