"""Native STRATA DevSystem tests (zero-Python std.dev + STR_DEV1 + build/strata dev)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STRATA_BIN = ROOT / "build" / "strata"
STRATAC_BIN = ROOT / "build" / "stratac"


def test_std_dev_native_ring_replay_and_agent(tmp_path: Path) -> None:
    ring_path = tmp_path / "app.dev"
    prog = tmp_path / "demo_dev.core"
    exe = tmp_path / "demo_dev"

    prog.write_text(
        "import std.dev\n\n"
        "fn calc(price: i64, qty: i64) -> i64 {\n"
        "    dev.fn_enter(\"calc\", 3)\n"
        "    total = price * qty\n"
        "    dev.var_write(\"total\", 0, total, 5)\n"
        "    if qty < 0 {\n"
        "        dev.branch(1, 1, 7)\n"
        "        dev.log_event(2, \"neg_qty\", qty, 8)\n"
        "        dev.fn_exit(\"calc\", -1)\n"
        "        return -1\n"
        "    }\n"
        "    dev.branch(1, 0, 7)\n"
        "    dev.fn_exit(\"calc\", total)\n"
        "    return total\n"
        "}\n\n"
        "dev.init(0x1234abcd)\n"
        f"rc = dev.attach_ring(\"{ring_path}\", 16384)\n"
        "assert(rc != -1)\n"
        "dev.prog_start(\"demo_dev\")\n"
        "a = calc(120, 5)\n"
        "dev.checkpoint(\"after_a\", 24, a, 0)\n"
        "dev.var_write(\"api_token\", 111, 999, 25)\n"
        "b = calc(120, -4)\n"
        "dev.checkpoint(\"after_b\", 27, a, b)\n"
        "dev.prog_exit(0)\n"
        "assert(dev.branches_both() == 1)\n"
        "assert(dev.checkpoints() == 2)\n"
        "assert(dev.dropped() == 0)\n"
        "print(a + b)\n"
        "test \"native smoke\" {\n"
        "    assert(calc(2, 3) == 6)\n"
        "}\n",
        encoding="utf-8",
    )

    c = subprocess.run([str(STRATAC_BIN), str(prog), str(exe)], capture_output=True, text=True)
    assert c.returncode == 0, f"stratac failed:\n{c.stdout}\n{c.stderr}"

    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, f"binary failed:\n{r.stdout}\n{r.stderr}"
    assert r.stdout.strip() == "599"
    assert ring_path.exists()

    # 1. features advertises dev + std.dev without Python
    feat = json.loads(subprocess.check_output([str(STRATA_BIN), "features"], text=True))
    assert "dev" in feat["commands"]
    assert "std.dev" in feat["stdlib"]

    # 2. strata dev status --json (zero-Python native path)
    st_proc = subprocess.run([str(STRATA_BIN), "dev", "status", str(prog), "--json"], capture_output=True, text=True)
    assert st_proc.returncode == 0, st_proc.stderr
    st = json.loads(st_proc.stdout)
    assert st["engine"] == "native"
    assert st["imports_std_dev"] is True
    assert st["embedded_tests"] == 1
    assert st["engines"]["native_stratac"] is True

    # 3. strata dev events --type=function.enter --json
    ev_proc = subprocess.run(
        [str(STRATA_BIN), "dev", "events", str(ring_path), "--type=function.enter", "--json"],
        capture_output=True, text=True,
    )
    assert ev_proc.returncode == 0, ev_proc.stderr
    evs = [json.loads(ln) for ln in ev_proc.stdout.strip().splitlines()]
    assert len(evs) == 2
    assert all(e["label"] == "calc" for e in evs)

    # 4. strata dev replay --seek=1
    rp_proc = subprocess.run(
        [str(STRATA_BIN), "dev", "replay", str(ring_path), "--seek=1", "--json"],
        capture_output=True, text=True,
    )
    assert rp_proc.returncode == 0, rp_proc.stderr
    cp = json.loads(rp_proc.stdout.strip())
    assert cp["type"] == "checkpoint"
    assert cp["label"] == "after_b"
    assert cp["a"] == 600 and cp["b"] == -1

    # 5. strata dev agent summary + secret redaction on variable.write
    ag_sum = json.loads(subprocess.check_output(
        [str(STRATA_BIN), "dev", "agent", str(ring_path), "--tool=summary"], text=True
    ))
    assert ag_sum["engine"] == "native"
    assert ag_sum["checkpoints"] == 2
    assert ag_sum["dropped"] == 0

    ag_ev = subprocess.check_output(
        [str(STRATA_BIN), "dev", "agent", str(ring_path), "--tool=events", "--type=variable.write"], text=True
    )
    parsed_ev = [json.loads(ln) for ln in ag_ev.strip().splitlines()]
    tok = [e for e in parsed_ev if e["label"] == "api_token"]
    assert tok and tok[0]["a"] == "<REDACTED>" and tok[0]["b"] == "<REDACTED>"


def test_std_dev_ring_wrap_reports_dropped(tmp_path: Path) -> None:
    ring_path = tmp_path / "small.dev"
    prog = tmp_path / "wrap_dev.core"
    exe = tmp_path / "wrap_dev"

    prog.write_text(
        "import std.dev\n"
        f"dev.attach_ring(\"{ring_path}\", 1024)\n"
        "for i in 0..20 {\n"
        "    dev.var_write(\"counter\", i, i + 1, 5)\n"
        "}\n"
        "assert(dev.dropped() == 12)\n"
        "assert(dev.count() == 8)\n"
        "print(dev.total_emitted())\n",
        encoding="utf-8",
    )
    c = subprocess.run([str(STRATAC_BIN), str(prog), str(exe)], capture_output=True, text=True)
    assert c.returncode == 0, f"{c.stdout}\n{c.stderr}"
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, f"{r.stdout}\n{r.stderr}"
    assert r.stdout.strip() == "20"

    ag_sum = json.loads(subprocess.check_output(
        [str(STRATA_BIN), "dev", "agent", str(ring_path), "--tool=summary"], text=True
    ))
    assert ag_sum["slots"] == 8
    assert ag_sum["retained"] == 8
    assert ag_sum["dropped"] == 12
    assert ag_sum["total_emitted"] == 20
