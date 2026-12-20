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


def test_global_table_aggregations_inside_fn(run_elf):
    src = """
table metrics[8] {
    val: i64
    lim: i64
    weight: i64
}

fn fill_metrics() -> i64 {
    i: i64 = 0
    loop i < 8 {
        metrics.val[i] = i * 10
        metrics.lim[i] = 25
        metrics.weight[i] = i + 1
        i = i + 1
    }
    return 0
}

fn count_over() -> i64 {
    return metrics.count(val > lim)
}

fn total_val() -> i64 {
    return metrics.sum(val)
}

fn min_val() -> i64 {
    return metrics.min(val)
}

fn max_val() -> i64 {
    return metrics.max(val)
}

fn filtered_weight() -> i64 {
    return metrics.filter(val > lim).sum(weight)
}

fill_metrics()
c: i64 = count_over()
s: i64 = total_val()
mn: i64 = min_val()
mx: i64 = max_val()
fw: i64 = filtered_weight()
# vals: 0, 10, 20, 30, 40, 50, 60, 70 -> count(>25) = 5, sum = 280, min = 0, max = 70
# weights where val > 25 (i=3..7): 4+5+6+7+8 = 30
if c == 5 {
    if s == 280 {
        if mn == 0 {
            if mx == 70 {
                if fw == 30 {
                    exit(0)
                }
            }
        }
    }
}
exit(1)
"""
    elf_bytes = compile_to_elf64(src, filename="global_table_agg.core")
    proc = run_elf(elf_bytes, name="global_table_agg")
    assert proc.returncode == 0
    assert proc.stdout == b""
    assert proc.stderr == b""

