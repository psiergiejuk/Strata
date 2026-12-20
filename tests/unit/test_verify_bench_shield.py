from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_strata_verify_report_text_and_json():
    ex = str(REPO_ROOT / "examples" / "telemetry_engine.core")

    # 1) Human-readable verification report
    p_txt = _run_cli("verify", ex)
    assert p_txt.returncode == 0, p_txt.stderr
    assert "STRATA VERIFICATION REPORT" in p_txt.stdout
    assert "[STATIC PROOF] W^X ELF64" in p_txt.stdout
    assert "[STATIC PROOF] Reproducible build" in p_txt.stdout
    assert "[STATIC PROOF] Effect contracts" in p_txt.stdout
    assert "[TESTED] Built-in tests" in p_txt.stdout

    # 2) Machine-readable JSON report for CI / AI agents
    p_json = _run_cli("verify", "--json", ex)
    assert p_json.returncode == 0, p_json.stderr
    data = json.loads(p_json.stdout)
    assert data["passed"] is True
    assert data["wx_elf64"]["passed"] is True
    assert data["reproducible"]["passed"] is True
    assert len(data["reproducible"]["sha256"]) == 64
    assert data["tests"]["passed"] is True
    assert data["tests"]["count"] >= 2
    assert data["simd"]["vectorized"] >= 1


def test_native_benchmark_blocks_and_zero_byte_prod_stripping(tmp_path: Path):
    src = tmp_path / "bench_demo.core"
    src.write_text(
        "fn work(n: i64) -> i64 {\n"
        "  s = 0\n"
        "  for i in 0..n {\n"
        "    s += i\n"
        "  }\n"
        "  return s\n"
        "}\n"
        'benchmark "sum_100_secret_bench_name" {\n'
        "  r = work(100)\n"
        "}\n"
        "exit(0)\n",
        encoding="utf-8",
    )

    # 1) Production build strips benchmark blocks completely (0 bytes)
    prod_bin = tmp_path / "prod_bin"
    cb = _run_cli("build", str(src), "-o", str(prod_bin))
    assert cb.returncode == 0, cb.stderr
    assert b"sum_100_secret_bench_name" not in prod_bin.read_bytes()

    # 2) `./strata bench` compiles and runs the native benchmark with monotonic timing
    br = _run_cli("bench", str(src))
    assert br.returncode == 0, br.stderr
    assert "BENCH sum_100_secret_bench_name:" in br.stdout
    assert "ns (1000 iters)" in br.stdout


def test_strata_shield_protect_obfuscates_strings_and_sign_verifies_tampering(tmp_path: Path):
    src = tmp_path / "secret_app.core"
    src.write_text(
        'print("SUPER_SECRET_LICENSE_TOKEN_2026")\n'
        "exit(0)\n",
        encoding="utf-8",
    )
    out_bin = tmp_path / "secret_app"

    # 1) Build with --protect: string literal must NOT appear in plaintext inside ELF64
    cb = _run_cli("build", "--protect", str(src), "-o", str(out_bin))
    assert cb.returncode == 0, cb.stderr
    raw_elf = out_bin.read_bytes()
    assert b"SUPER_SECRET_LICENSE_TOKEN_2026" not in raw_elf

    # Binary still executes normally and prints the exact decoded string
    run = subprocess.run([str(out_bin)], capture_output=True, text=True, check=False)
    assert run.returncode == 0
    assert run.stdout == "SUPER_SECRET_LICENSE_TOKEN_2026\n"

    # 2) Sign & verify-sig: passes on authentic binary, fails after 1-byte tamper
    sg = _run_cli("sign", str(out_bin), "--key", "release-key-1")
    assert sg.returncode == 0, sg.stderr
    vs_ok = _run_cli("verify-sig", str(out_bin), "--key", "release-key-1")
    assert vs_ok.returncode == 0, vs_ok.stderr
    assert "VERIFIED" in vs_ok.stdout

    # Tamper 1 byte at end of ELF
    tampered = bytearray(raw_elf)
    tampered[-1] ^= 0xFF
    out_bin.write_bytes(bytes(tampered))
    vs_bad = _run_cli("verify-sig", str(out_bin), "--key", "release-key-1")
    assert vs_bad.returncode != 0
    assert "TAMPERED" in vs_bad.stderr or "MISMATCH" in vs_bad.stderr
