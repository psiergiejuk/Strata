from __future__ import annotations

import pytest

from strata.backend.elf64 import emit_from_core0
from strata.ir.span import ContractError
from strata.pipeline import compile_all_layers


def test_no_io_allows_pure_function(run_elf):
    src = (
        "@no_alloc\n"
        "@no_io\n"
        "fn pure_calc(a: i64, b: i64) -> i64 {\n"
        "  return a * b + 2\n"
        "}\n"
        "exit(pure_calc(5, 8))\n"
    )
    layers = compile_all_layers(src, filename="pure.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="pure")
    assert proc.returncode == 42


def test_no_io_rejects_direct_print():
    src = (
        "@no_io\n"
        "fn bad_fn() -> i64 {\n"
        '  print("nope")\n'
        "  return 0\n"
        "}\n"
        "exit(bad_fn())\n"
    )
    with pytest.raises(ContractError, match="@no_io"):
        compile_all_layers(src, filename="bad_io.core")


def test_no_io_rejects_transitive_io_call():
    src = (
        "fn logger() -> i64 {\n"
        '  print("hi")\n'
        "  return 1\n"
        "}\n"
        "@no_io\n"
        "fn hot_path() -> i64 {\n"
        "  return logger()\n"
        "}\n"
        "exit(hot_path())\n"
    )
    with pytest.raises(ContractError, match="@no_io"):
        compile_all_layers(src, filename="trans_io.core")


def test_defer_runs_lifo_on_return_and_scope_exit(run_elf):
    src = (
        "fn work() -> i64 {\n"
        '  defer print("second")\n'
        '  defer print("first")\n'
        '  print("body")\n'
        "  return 42\n"
        "}\n"
        "r = work()\n"
        "exit(r)\n"
    )
    layers = compile_all_layers(src, filename="defer_demo.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="defer_demo")
    assert proc.returncode == 42
    assert proc.stdout.decode() == "body\nfirst\nsecond\n"


def test_print_string_interpolation(run_elf):
    src = (
        'name = "STRATA"\n'
        "port = 8080\n"
        'print("Server {name} on port {port}!")\n'
        "exit(0)\n"
    )
    layers = compile_all_layers(src, filename="interp_print.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="interp_print")
    assert proc.returncode == 0
    assert proc.stdout.decode() == "Server STRATA on port 8080!\n"


def test_doc_comments_doctests_and_strata_doc_cli(tmp_path):
    import subprocess
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    sample = tmp_path / "documented.core"
    sample.write_text(
        "//! Math helper module.\n"
        "/// Doubles an integer.\n"
        "/// ```strata\n"
        "/// assert(double(21) == 42)\n"
        "/// ```\n"
        "@no_alloc\n"
        "@no_io\n"
        "fn double(x: i64) -> i64 {\n"
        "  return x * 2\n"
        "}\n"
        "exit(0)\n",
        encoding="utf-8",
    )

    # 1) ./strata doc generates Markdown with signature, contracts, and description
    doc_res = subprocess.run(
        [str(repo_root / "strata"), "doc", str(sample)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert doc_res.returncode == 0, doc_res.stderr
    assert "Math helper module." in doc_res.stdout
    assert "fn double(x: i64) -> i64" in doc_res.stdout
    assert "@no_alloc" in doc_res.stdout
    assert "@no_io" in doc_res.stdout

    # 2) ./strata test automatically executes doctests!
    test_res = subprocess.run(
        [str(repo_root / "strata"), "test", str(sample)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert test_res.returncode == 0, test_res.stderr
    assert "PASS doc:double" in test_res.stdout


def test_pure_and_no_syscall_contracts_pass_and_reject_violations(run_elf):
    ok_src = (
        "@pure\n"
        "fn sq(x: i64) -> i64 {\n"
        "  return x * x\n"
        "}\n"
        "@no_syscall\n"
        "fn add_sq(a: i64, b: i64) -> i64 {\n"
        "  return sq(a) + b\n"
        "}\n"
        "exit(add_sq(6, 6))\n"
    )
    layers = compile_all_layers(ok_src, filename="pure_ok.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="pure_ok")
    assert proc.returncode == 42

    # @pure rejects global buffer mutation (even without I/O)
    mut_src = (
        "buf g[16]\n"
        "@pure\n"
        "fn mutate_global(v: i64) -> i64 {\n"
        "  g[0] = v\n"
        "  return v\n"
        "}\n"
        "exit(mutate_global(1))\n"
    )
    with pytest.raises(ContractError, match="@pure"):
        compile_all_layers(mut_src, filename="pure_mut.core")

    # @pure rejects transitive I/O
    trans_pure = (
        "fn log_it() -> i64 {\n"
        '  print("side effect")\n'
        "  return 1\n"
        "}\n"
        "@pure\n"
        "fn calc() -> i64 {\n"
        "  return log_it()\n"
        "}\n"
        "exit(calc())\n"
    )
    with pytest.raises(ContractError, match="@pure"):
        compile_all_layers(trans_pure, filename="pure_trans.core")

    # @no_syscall rejects transitive exit() syscall
    sys_src = (
        "fn abort_now() -> i64 {\n"
        "  exit(99)\n"
        "  return 0\n"
        "}\n"
        "@no_syscall\n"
        "fn safe_step() -> i64 {\n"
        "  return abort_now()\n"
        "}\n"
        "exit(safe_step())\n"
    )
    with pytest.raises(ContractError, match="@no_syscall"):
        compile_all_layers(sys_src, filename="nosys.core")
