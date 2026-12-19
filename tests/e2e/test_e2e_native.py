from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from strata.pipeline import compile_to_elf64

PROGRAMS_DIR = Path(__file__).parent / "programs"


@pytest.mark.parametrize(
    ("program_name", "expected_code"),
    [
        ("exit0.core", 0),
        ("exit42.core", 42),
        ("exit255.core", 255),
        ("arith.core", 14),
        ("vars_complex.core", 7),
        ("fib.core", 55),
        ("if_else.core", 123),
        ("fn_add.core", 42),
        ("fn_fact.core", 120),
        ("inline_core1.core", 42),
        ("table_soa.core", 24),
        ("table_simd.core", 24),
    ],
)
def test_compile_and_execute_native_elf64(run_elf, program_name: str, expected_code: int):
    src_path = PROGRAMS_DIR / program_name
    elf_bytes = compile_to_elf64(src_path.read_text(encoding="utf-8"), filename=program_name)

    proc = run_elf(elf_bytes, name=program_name.replace(".core", ""))
    assert proc.returncode == expected_code
    assert proc.stdout == b""
    assert proc.stderr == b""


@pytest.mark.skipif(shutil.which("readelf") is None, reason="readelf not available")
def test_emitted_binary_validates_with_readelf(tmp_path: Path):
    elf_bytes = compile_to_elf64("exit(42)\n", filename="exit42.core")
    exe = tmp_path / "exit42"
    exe.write_bytes(elf_bytes)

    res = subprocess.run(["readelf", "-h", str(exe)], capture_output=True, text=True, check=False)
    assert res.returncode == 0
    assert "ELF64" in res.stdout
    assert "EXEC" in res.stdout
    assert "Advanced Micro Devices X86-64" in res.stdout


@pytest.mark.parametrize(
    ("program_name", "expected_stdout", "expected_code"),
    [
        ("hello.core", b"Hello, STRATA!\n", 0),
        ("multi_print.core", b"Line 1\nLine 2\n", 7),
    ],
)
def test_compile_and_execute_print_programs(
    run_elf,
    program_name: str,
    expected_stdout: bytes,
    expected_code: int,
):
    src_path = PROGRAMS_DIR / program_name
    elf_bytes = compile_to_elf64(src_path.read_text(encoding="utf-8"), filename=program_name)

    proc = run_elf(elf_bytes, name=program_name.replace(".core", ""))
    assert proc.returncode == expected_code
    assert proc.stdout == expected_stdout
    assert proc.stderr == b""
