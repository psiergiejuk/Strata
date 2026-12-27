#!/usr/bin/env python3
"""STRATA Suite Runner — measures Performance (P), Capability (C), and Quality (Q)
across `suite/performance/*` projects against C (gcc -O0/-O2/-O3 -march=native) and Rust (rustc -O / opt-level=3 target-cpu=native).

Emits:
  - Markdown summary table on stdout
  - Structured JSON report in `suite/reports/latest.json`
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

SUITE_DIR = Path(__file__).resolve().parent
ROOT_DIR = SUITE_DIR.parent
REPORTS_DIR = SUITE_DIR / "reports"


def _cli_env() -> dict[str, str]:
    env = dict(os.environ)
    src = str(ROOT_DIR / "src")
    env["PYTHONPATH"] = f"{src}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src
    return env


def _run_strata(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(ROOT_DIR / "build" / "strata"), *args],
        cwd=cwd,
        env=_cli_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def _measure(cmd: list[str], warmup: int = 2, runs: int = 7) -> tuple[str, float, float]:
    out = ""
    for _ in range(warmup):
        r = subprocess.run(cmd, capture_output=True, text=True, check=True)
        out = r.stdout.strip()
    times: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        r = subprocess.run(cmd, capture_output=True, text=True, check=True)
        dt = (time.perf_counter() - t0) * 1000.0
        assert r.stdout.strip() == out
        times.append(dt)
    times.sort()
    med = statistics.median(times)
    p95 = times[min(len(times) - 1, int(len(times) * 0.95))]
    return out, round(med, 2), round(p95, 2)


def run_project(proj_dir: Path) -> dict[str, Any]:
    name = proj_dir.name
    # 1. Quality: strata test --json (native tests + @mutate) & strata verify --json (W^X, contracts, reproducible SHA-256)
    t_res = _run_strata("test", "--json", cwd=proj_dir)
    if t_res.returncode != 0:
        raise RuntimeError(f"[{name}] strata test failed:\n{t_res.stdout}\n{t_res.stderr}")
    t_json = json.loads(t_res.stdout)

    v_res = _run_strata("verify", "--json", cwd=proj_dir)
    if v_res.returncode != 0:
        raise RuntimeError(f"[{name}] strata verify failed:\n{v_res.stdout}\n{v_res.stderr}")
    v_json = json.loads(v_res.stdout)

    # 2. Build STRATA + reference C/Rust in temp dir, then measure interleaved (round-robin)
    # so every compiler sees the same CPU turbo/thermal state.
    results: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        bins: list[tuple[str, Path]] = []
        s_bin = tmp / f"{name}_strata"
        b_res = _run_strata("build", "--json", "-o", str(s_bin), cwd=proj_dir)
        assert b_res.returncode == 0, b_res.stdout + b_res.stderr
        bins.append(("strata", s_bin))

        ref_c = proj_dir / "ref.c"
        if ref_c.exists() and shutil.which("gcc"):
            for opt, flags in (("O0", ["-O0"]), ("O2", ["-O2"]), ("O3_native", ["-O3", "-march=native"])):
                c_bin = tmp / f"{name}_c_{opt}"
                subprocess.run(["gcc", *flags, str(ref_c), "-o", str(c_bin)], check=True)
                bins.append((f"c_{opt}", c_bin))

        ref_rs = proj_dir / "ref.rs"
        if ref_rs.exists() and shutil.which("rustc"):
            for rkey, rflags in (
                ("rust_O", ["-O"]),
                ("rust_O3_native", ["-C", "opt-level=3", "-C", "target-cpu=native"]),
            ):
                rs_bin = tmp / f"{name}_{rkey}"
                subprocess.run(["rustc", *rflags, "-C", "strip=symbols", str(ref_rs), "-o", str(rs_bin)], check=True)
                bins.append((rkey, rs_bin))

        outs: dict[str, str] = {}
        times_map: dict[str, list[float]] = {k: [] for k, _ in bins}
        for r in range(9):
            for k, bp in bins:
                t0 = time.perf_counter()
                proc = subprocess.run([str(bp)], capture_output=True, text=True, check=True)
                dt = (time.perf_counter() - t0) * 1000.0
                out = proc.stdout.strip()
                if k not in outs:
                    outs[k] = out
                else:
                    assert out == outs[k], f"[{name}] {k} non-deterministic output: {out} != {outs[k]}"
                if r >= 2:
                    times_map[k].append(dt)

        s_out = outs["strata"]
        for k, bp in bins:
            assert outs[k] == s_out, f"[{name}] {k} checksum mismatch: {outs[k]} != {s_out}"
            ts = sorted(times_map[k])
            med = round(statistics.median(ts), 2)
            p95 = round(ts[min(len(ts) - 1, int(len(ts) * 0.95))], 2)
            results[k] = {
                "median_ms": med,
                "p95_ms": p95,
                "bytes": bp.stat().st_size,
                "checksum": outs[k],
            }

    tests_passed = t_json.get("passed", t_json.get("tests", {}).get("passed", 0))
    muts = t_json.get("mutations", [])
    wx_ok = v_json.get("wx_elf64", {}).get("passed", v_json.get("ok", False))
    repro = v_json.get("reproducible", {}).get("passed", v_json.get("ok", False))
    simd_v = v_json.get("simd", {}).get("vectorized", 0)
    return {
        "project": name,
        "checksum": results["strata"]["checksum"],
        "quality": {
            "tests_passed": tests_passed,
            "mutations": muts,
            "wx_ok": wx_ok,
            "reproducible": repro,
            "simd_vectorized": simd_v,
        },
        "performance": results,
    }


def main() -> int:
    perf_root = SUITE_DIR / "performance"
    projects = sorted(p for p in perf_root.iterdir() if p.is_dir() and (p / "strata.toml").exists())
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "projects": [],
    }

    print("| Project | STRATA (ms / B) | C `-O0` | C `-O2` | C `-O3 -march=native` | Rust `-O` | Rust `opt=3 native` | Quality (Tests / @mutate / W^X / SIMD) |")
    print("|---|---:|---:|---:|---:|---:|---:|---|")
    for proj in projects:
        res = run_project(proj)
        report["projects"].append(res)
        p = res["performance"]
        q = res["quality"]
        s = p["strata"]
        c0 = f"{p['c_O0']['median_ms']:.2f}" if "c_O0" in p else "—"
        c2 = f"{p['c_O2']['median_ms']:.2f}" if "c_O2" in p else "—"
        c3 = f"{p['c_O3_native']['median_ms']:.2f}" if "c_O3_native" in p else "—"
        rs = f"{p['rust_O']['median_ms']:.2f}" if "rust_O" in p else "—"
        rs3 = f"{p['rust_O3_native']['median_ms']:.2f}" if "rust_O3_native" in p else "—"
        mut_s = f"{q['mutations'][0]['mutation_score']:.0f}%" if q["mutations"] else "—"
        print(
            f"| `{res['project']}` | **{s['median_ms']:.2f} ms** ({s['bytes']} B) | {c0} | {c2} | {c3} | {rs} | {rs3} | "
            f"{q['tests_passed']} PASS / {mut_s} / W^X={'OK' if q['wx_ok'] else 'FAIL'} / SIMD={q['simd_vectorized']} |"
        )

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "latest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
