#!/usr/bin/env python3
"""Benchmark runner: STRATA vs C (gcc -O0/-O2/-O3 -march=native), Rust (rustc -O / opt-level=3 target-cpu=native), Java, Node.js, Python 3."""

from __future__ import annotations

import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
ROOT_DIR = BENCH_DIR.parent
BIN_DIR = BENCH_DIR / "bin"


def _run_cmd(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(cmd, capture_output=True, check=check)


def _fmt_size(path: Path | None) -> str:
    if path is None or not path.exists():
        return "—"
    size = path.stat().st_size
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


def _measure(cmd: list[str], expected_rc: int, runs: int = 3) -> float:
    times: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, capture_output=True, check=False)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if proc.returncode != expected_rc:
            raise RuntimeError(
                f"Command {' '.join(cmd)} returned {proc.returncode}, expected {expected_rc}\n"
                f"stderr: {proc.stderr.decode(errors='replace')}"
            )
        times.append(elapsed_ms)
        if elapsed_ms > 1500.0:
            break  # 1 run is enough for slow >1.5s runtimes
    return statistics.median(times)


def build_all() -> None:
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    strata = str(ROOT_DIR / "strata")

    # STRATA
    _run_cmd([strata, "build", str(BENCH_DIR / "soa_table.core"), "-o", str(BIN_DIR / "soa_strata")])
    _run_cmd([strata, "build", str(BENCH_DIR / "soa_table_simd.core"), "-o", str(BIN_DIR / "soa_strata_avx2")])
    _run_cmd([strata, "build", str(BENCH_DIR / "fib35.core"), "-o", str(BIN_DIR / "fib_strata")])
    _run_cmd([strata, "build", str(BENCH_DIR / "file_io.core"), "-o", str(BIN_DIR / "fio_strata")])

    # C (gcc -O0, -O2, and -O3 -march=native for apples-to-apples AVX2)
    if shutil.which("gcc"):
        _run_cmd(["gcc", "-O0", str(BENCH_DIR / "soa_table.c"), "-o", str(BIN_DIR / "soa_c_O0")])
        _run_cmd(["gcc", "-O2", str(BENCH_DIR / "soa_table.c"), "-o", str(BIN_DIR / "soa_c_O2")])
        _run_cmd(["gcc", "-O3", "-march=native", str(BENCH_DIR / "soa_table.c"), "-o", str(BIN_DIR / "soa_c_O3_native")])
        _run_cmd(["gcc", "-O0", str(BENCH_DIR / "fib35.c"), "-o", str(BIN_DIR / "fib_c_O0")])
        _run_cmd(["gcc", "-O2", str(BENCH_DIR / "fib35.c"), "-o", str(BIN_DIR / "fib_c_O2")])
        _run_cmd(["gcc", "-O3", "-march=native", str(BENCH_DIR / "fib35.c"), "-o", str(BIN_DIR / "fib_c_O3_native")])
        _run_cmd(["gcc", "-O2", str(BENCH_DIR / "file_io.c"), "-o", str(BIN_DIR / "fio_c_O2")])
        _run_cmd(["gcc", "-O3", "-march=native", str(BENCH_DIR / "file_io.c"), "-o", str(BIN_DIR / "fio_c_O3_native")])

    # Rust (rustc -O and -C opt-level=3 -C target-cpu=native)
    if shutil.which("rustc"):
        _run_cmd(["rustc", "-O", "-C", "strip=symbols", str(BENCH_DIR / "soa_table.rs"), "-o", str(BIN_DIR / "soa_rust")])
        _run_cmd(["rustc", "-C", "opt-level=3", "-C", "target-cpu=native", "-C", "strip=symbols", str(BENCH_DIR / "soa_table.rs"), "-o", str(BIN_DIR / "soa_rust_native")])
        _run_cmd(["rustc", "-O", "-C", "strip=symbols", str(BENCH_DIR / "fib35.rs"), "-o", str(BIN_DIR / "fib_rust")])
        _run_cmd(["rustc", "-C", "opt-level=3", "-C", "target-cpu=native", "-C", "strip=symbols", str(BENCH_DIR / "fib35.rs"), "-o", str(BIN_DIR / "fib_rust_native")])
        _run_cmd(["rustc", "-O", "-C", "strip=symbols", str(BENCH_DIR / "file_io.rs"), "-o", str(BIN_DIR / "fio_rust")])
        _run_cmd(["rustc", "-C", "opt-level=3", "-C", "target-cpu=native", "-C", "strip=symbols", str(BENCH_DIR / "file_io.rs"), "-o", str(BIN_DIR / "fio_rust_native")])

    # Java (javac)
    if shutil.which("javac") and shutil.which("java"):
        _run_cmd(["javac", "-d", str(BIN_DIR), str(BENCH_DIR / "SoaTable.java")])
        _run_cmd(["javac", "-d", str(BIN_DIR), str(BENCH_DIR / "Fib35.java")])
        _run_cmd(["javac", "-d", str(BIN_DIR), str(BENCH_DIR / "FileIo.java")])


def run_suite(title: str, expected_rc: int, entries: list[tuple[str, list[str], Path | None]]) -> None:
    print(f"\n### {title} (expected exit code: {expected_rc})")
    print(f"| {'Language / Compiler':<22} | {'Median Time':>12} | {'Binary Size':>11} | {'vs STRATA':>10} |")
    print(f"|{'-' * 24}|{'-' * 14}:|{'-' * 13}:|{'-' * 12}:|")

    results: list[tuple[str, float, str]] = []
    for label, cmd, bin_path in entries:
        if not shutil.which(cmd[0]) and not Path(cmd[0]).exists():
            continue
        ms = _measure(cmd, expected_rc=expected_rc)
        results.append((label, ms, _fmt_size(bin_path)))

    strata_ms = next((ms for label, ms, _ in results if label.startswith("STRATA")), 1.0)
    for label, ms, size_s in results:
        ratio = ms / strata_ms
        ratio_s = "1.00x" if label.startswith("STRATA") else f"{ratio:.2f}x"
        print(f"| {label:<22} | {ms:>9.1f} ms | {size_s:>11} | {ratio_s:>10} |")


def main() -> int:
    print("Building benchmarks...")
    build_all()
    py_label = f"Python {sys.version_info.major}.{sys.version_info.minor}"

    soa_entries: list[tuple[str, list[str], Path | None]] = [
        ("STRATA (AVX2 SIMD)", [str(BIN_DIR / "soa_strata_avx2")], BIN_DIR / "soa_strata_avx2"),
        ("STRATA (scalar loop)", [str(BIN_DIR / "soa_strata")], BIN_DIR / "soa_strata"),
        ("C (gcc -O3 -march=native)", [str(BIN_DIR / "soa_c_O3_native")], BIN_DIR / "soa_c_O3_native"),
        ("C (gcc -O2)", [str(BIN_DIR / "soa_c_O2")], BIN_DIR / "soa_c_O2"),
        ("C (gcc -O0)", [str(BIN_DIR / "soa_c_O0")], BIN_DIR / "soa_c_O0"),
        ("Rust (opt=3 native)", [str(BIN_DIR / "soa_rust_native")], BIN_DIR / "soa_rust_native"),
        ("Rust (rustc -O)", [str(BIN_DIR / "soa_rust")], BIN_DIR / "soa_rust"),
        ("Java (OpenJDK)", ["java", "-cp", str(BIN_DIR), "SoaTable"], BIN_DIR / "SoaTable.class"),
        ("Node.js (V8)", ["node", str(BENCH_DIR / "soa_table.js")], None),
        (py_label, [sys.executable, str(BENCH_DIR / "soa_table.py")], None),
    ]
    run_suite("Benchmark 1: Columnar SoA Table (10,000,000 rows, 160 MB)", 2_499_999 & 0xFF, soa_entries)

    fib_entries: list[tuple[str, list[str], Path | None]] = [
        ("STRATA (x86-64 ELF64)", [str(BIN_DIR / "fib_strata")], BIN_DIR / "fib_strata"),
        ("C (gcc -O3 -march=native)", [str(BIN_DIR / "fib_c_O3_native")], BIN_DIR / "fib_c_O3_native"),
        ("C (gcc -O2)", [str(BIN_DIR / "fib_c_O2")], BIN_DIR / "fib_c_O2"),
        ("C (gcc -O0)", [str(BIN_DIR / "fib_c_O0")], BIN_DIR / "fib_c_O0"),
        ("Rust (opt=3 native)", [str(BIN_DIR / "fib_rust_native")], BIN_DIR / "fib_rust_native"),
        ("Rust (rustc -O)", [str(BIN_DIR / "fib_rust")], BIN_DIR / "fib_rust"),
        ("Java (OpenJDK)", ["java", "-cp", str(BIN_DIR), "Fib35"], BIN_DIR / "Fib35.class"),
        ("Node.js (V8)", ["node", str(BENCH_DIR / "fib35.js")], None),
        (py_label, [sys.executable, str(BENCH_DIR / "fib35.py")], None),
    ]
    run_suite("Benchmark 2: Recursive fib(35)", 9_227_465 & 0xFF, fib_entries)

    fio_entries: list[tuple[str, list[str], Path | None]] = [
        ("STRATA (x86-64 ELF64)", [str(BIN_DIR / "fio_strata")], BIN_DIR / "fio_strata"),
        ("C (gcc -O3 -march=native)", [str(BIN_DIR / "fio_c_O3_native")], BIN_DIR / "fio_c_O3_native"),
        ("C (gcc -O2)", [str(BIN_DIR / "fio_c_O2")], BIN_DIR / "fio_c_O2"),
        ("Rust (opt=3 native)", [str(BIN_DIR / "fio_rust_native")], BIN_DIR / "fio_rust_native"),
        ("Rust (rustc -O)", [str(BIN_DIR / "fio_rust")], BIN_DIR / "fio_rust"),
        ("Java (OpenJDK)", ["java", "-cp", str(BIN_DIR), "FileIo"], BIN_DIR / "FileIo.class"),
        ("Node.js (V8)", ["node", str(BENCH_DIR / "file_io.js")], None),
        (py_label, [sys.executable, str(BENCH_DIR / "file_io.py")], None),
    ]
    run_suite("Benchmark 3: File I/O (50k writes + 1.6 MB stream copy)", (50_000 * 32) & 0xFF, fio_entries)
    for tmpf in (Path("/tmp/strata_bench_a.txt"), Path("/tmp/strata_bench_b.txt")):
        tmpf.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
