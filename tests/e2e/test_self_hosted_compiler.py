from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from strata.backend.elf64 import emit_from_core0
from strata.pipeline import compile_all_layers

REPO_ROOT = Path(__file__).resolve().parents[2]
STRATAC_SRC = REPO_ROOT / "compiler" / "stratac.core"


def _build_stratac(tmp_path: Path) -> Path:
    src = STRATAC_SRC.read_text(encoding="utf-8")
    layers = compile_all_layers(src, filename="stratac.core", base_dir=STRATAC_SRC.parent)
    exe = tmp_path / "stratac"
    exe.write_bytes(emit_from_core0(layers["core0"]))
    exe.chmod(0o755)
    return exe


def test_stratac_compiles_hello_world(tmp_path: Path):
    stratac = _build_stratac(tmp_path)
    in_src = tmp_path / "hello.core"
    out_bin = tmp_path / "hello"
    in_src.write_text('print("Hello from stratac!")\nexit(0)\n', encoding="utf-8")

    comp = subprocess.run([str(stratac), str(in_src), str(out_bin)], capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"stratac failed: {comp.stdout} {comp.stderr}"
    assert out_bin.exists()

    if shutil.which("readelf"):
        re_res = subprocess.run(["readelf", "-h", str(out_bin)], capture_output=True, text=True, check=False)
        assert re_res.returncode == 0
        assert "ELF64" in re_res.stdout
        assert "Advanced Micro Devices X86-64" in re_res.stdout

    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 0
    assert run.stdout == "Hello from stratac!\n"


def test_stratac_compiles_variables_and_arithmetic(tmp_path: Path):
    stratac = _build_stratac(tmp_path)
    in_src = tmp_path / "math.core"
    out_bin = tmp_path / "math_bin"
    in_src.write_text(
        "# Self-hosted arithmetic test\n"
        "x = 10\n"
        "y = (x + 5) * 3 - 4 / 2\n"
        'print("Math OK")\n'
        "exit(y)\n",
        encoding="utf-8",
    )

    comp = subprocess.run([str(stratac), str(in_src), str(out_bin)], capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"stratac failed: {comp.stdout} {comp.stderr}"

    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 43
    assert run.stdout == "Math OK\n"


def test_stratac_compiles_if_loop_bitwise_and_hex(tmp_path: Path):
    stratac = _build_stratac(tmp_path)
    in_src = tmp_path / "ctrl.core"
    out_bin = tmp_path / "ctrl_bin"
    in_src.write_text(
        "i = 0\n"
        "total = 0\n"
        "loop i < 20 {\n"
        "  i = i + 1\n"
        "  if (i & 1) == 0 {\n"
        "    continue\n"
        "  }\n"
        "  if i > 10 {\n"
        "    break\n"
        "  }\n"
        "  total = total + i\n"
        "}\n"
        "mask = (0x1234 >> 8) & 0xFF\n"
        "if total == 25 and mask == 18 {\n"
        '  print("CTRL OK")\n'
        "  exit(total + mask)\n"
        "} else {\n"
        '  print("FAIL")\n'
        "  exit(1)\n"
        "}\n",
        encoding="utf-8",
    )

    comp = subprocess.run([str(stratac), str(in_src), str(out_bin)], capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"stratac failed: {comp.stdout} {comp.stderr}"

    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 43  # 25 + 18
    assert run.stdout == "CTRL OK\n"


def test_stratac_compiles_recursive_functions(tmp_path: Path):
    stratac = _build_stratac(tmp_path)
    in_src = tmp_path / "fns.core"
    out_bin = tmp_path / "fns_bin"
    in_src.write_text(
        "fn add3(a: i64, b: i64, c: i64) -> i64 {\n"
        "  return a + b + c\n"
        "}\n"
        "fn fib(n: i64) -> i64 {\n"
        "  if n <= 1 {\n"
        "    return n\n"
        "  }\n"
        "  return fib(n - 1) + fib(n - 2)\n"
        "}\n"
        "r = fib(10) + add3(1, 2, 3)\n"
        'print("FN OK")\n'
        "exit(r)\n",
        encoding="utf-8",
    )

    comp = subprocess.run([str(stratac), str(in_src), str(out_bin)], capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"stratac failed: {comp.stdout} {comp.stderr}"

    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 61  # 55 + 6
    assert run.stdout == "FN OK\n"


def test_stage1_full_self_hosting_bootstrap_fixed_point(tmp_path: Path):
    """True Stage 1 bootstrap:
    stratac0 (built by Python) -> compiles stratac.core -> stratac1
    stratac1 (100% self-hosted) -> compiles stratac.core -> stratac2
    Verify stratac1 == stratac2 byte-for-byte, and stratac2 compiles & runs programs!
    """
    stratac0 = _build_stratac(tmp_path)
    stratac1 = tmp_path / "stratac1"
    stratac2 = tmp_path / "stratac2"

    # Stage 1: stratac0 compiles stratac.core -> stratac1
    c1 = subprocess.run([str(stratac0), str(STRATAC_SRC), str(stratac1)], capture_output=True, text=True, check=False)
    assert c1.returncode == 0, f"Stage 1 failed: {c1.stdout} {c1.stderr}"
    assert stratac1.exists()

    # Stage 2: stratac1 (self-hosted!) compiles stratac.core -> stratac2
    c2 = subprocess.run([str(stratac1), str(STRATAC_SRC), str(stratac2)], capture_output=True, text=True, check=False)
    assert c2.returncode == 0, f"Stage 2 failed: {c2.stdout} {c2.stderr}"
    assert stratac2.exists()

    # Bit-for-bit reproducible self-hosting fixed point!
    assert stratac1.read_bytes() == stratac2.read_bytes()

    # Smoke-test stratac2 by compiling a recursive program using const, char literals, and +=
    prog_src = tmp_path / "fib_stage2.core"
    prog_bin = tmp_path / "fib_stage2"
    prog_src.write_text(
        "const TARGET = 10\n"
        "const CH_A = 'a'\n"
        "fn fib(n: i64) -> i64 {\n"
        "  if n <= 1 { return n }\n"
        "  return fib(n - 1) + fib(n - 2)\n"
        "}\n"
        "acc = fib(TARGET)\n"
        "acc += CH_A - 97\n"
        'print("STAGE 2 OK")\n'
        "exit(acc)\n",
        encoding="utf-8",
    )
    c3 = subprocess.run([str(stratac2), str(prog_src), str(prog_bin)], capture_output=True, text=True, check=False)
    assert c3.returncode == 0, f"Stage 2 compile failed: {c3.stdout} {c3.stderr}"
    run = subprocess.run([str(prog_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 55
    assert run.stdout == "STAGE 2 OK\n"
