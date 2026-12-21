"""Tests for native zero-Python `strata dev proc` and --protect non-dumpable hardening."""

from __future__ import annotations

import ctypes
import errno
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STRATA = ROOT / "build" / "strata"
STRATAC = ROOT / "build" / "stratac"


def _run_json(*args: str) -> tuple[int, dict]:
    proc = subprocess.run(
        [str(STRATA), *args],
        capture_output=True,
        text=True,
        timeout=15,
    )
    return proc.returncode, json.loads(proc.stdout.strip())


def test_dev_proc_lifecycle_and_protect_block(tmp_path: Path) -> None:
    v1_src = tmp_path / "svc_v1.core"
    v2_src = tmp_path / "svc_v2.core"
    v1_bin = tmp_path / "svc_v1"
    v2_bin = tmp_path / "svc_v2"
    prod_bin = tmp_path / "svc_prod"
    v1_src.write_text('import std.time\nprint("v1 ready")\nloop 1 == 1 { time.sleep_ms(100) }\n')
    v2_src.write_text('import std.time\nprint("v2 ready")\nloop 1 == 1 { time.sleep_ms(100) }\n')

    assert subprocess.run([str(STRATAC), str(v1_src), str(v1_bin)], check=True).returncode == 0
    assert subprocess.run([str(STRATAC), str(v2_src), str(v2_bin)], check=True).returncode == 0
    assert subprocess.run([str(STRATAC), "--protect", str(v2_src), str(prod_bin)], check=True).returncode == 0

    sid = f"pytest_{os.getpid()}"
    obs_sid = f"pytest_obs_{os.getpid()}"
    prod_sid = f"pytest_prod_{os.getpid()}"
    try:
        rc, st = _run_json("dev", "proc", "start", str(v2_bin), "--prev", str(v1_bin), "--session", sid, "--json")
        assert rc == 0 and st["ok"] is True and st["state"] == "RUNNING"
        pid1 = st["pid"]

        rc, paused = _run_json("dev", "proc", "pause", sid, "--json")
        assert rc == 0 and paused["state"] == "PAUSED"

        # Stopping a PAUSED process must wake it cleanly with SIGCONT before SIGTERM
        rc, resumed = _run_json("dev", "proc", "resume", sid, "--json")
        assert rc == 0 and resumed["state"] == "RUNNING"

        rc, rst = _run_json("dev", "proc", "restart", sid, "--last-build", "--json")
        assert rc == 0 and rst["state"] == "RUNNING" and rst["pid"] != pid1
        assert rst["bin"] == str(v1_bin) and rst["prev_bin"] == str(v2_bin)

        rc, dmp = _run_json("dev", "proc", "dump", sid, "--json")
        assert rc == 0 and "v1 ready" in dmp["log_tail"]

        # Pause again and verify stop wakes and exits cleanly
        rc, paused2 = _run_json("dev", "proc", "pause", sid, "--json")
        assert rc == 0 and paused2["state"] == "PAUSED"
        rc, stopped = _run_json("dev", "proc", "stop", sid, "--json")
        assert rc == 0 and stopped["state"] == "EXITED"

        rc, det = _run_json("dev", "proc", "detach", sid, "--json")
        assert rc == 0 and det["ok"] is True

        # Observe-only profile must block control operations
        rc, obs = _run_json("dev", "proc", "start", str(v1_bin), "--session", obs_sid, "--profile", "observe", "--json")
        assert rc == 0 and obs["profile"] == "observe"
        rc, denied_prof = _run_json("dev", "proc", "pause", obs_sid, "--json")
        assert rc == 1 and denied_prof["code"] == "E_FORBIDDEN_PROFILE"
        try:
            os.killpg(obs["pgid"], 9)
        except ProcessLookupError:
            pass

        # --protect binary must be rejected by dev proc start
        rc, denied_start = _run_json("dev", "proc", "start", str(prod_bin), "--session", prod_sid, "--json")
        assert rc == 1 and denied_start["code"] == "E_PROD_BINARY"

        # Standalone --protect binary must block both dev proc attach AND kernel ptrace(ATTACH)
        prod_proc = subprocess.Popen([str(prod_bin)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(0.1)
            rc, denied_att = _run_json("dev", "proc", "attach", str(prod_proc.pid), "--session", prod_sid, "--json")
            assert rc == 1 and denied_att["code"] == "E_PROD_BINARY"
            libc = ctypes.CDLL("libc.so.6", use_errno=True)
            ctypes.set_errno(0)
            pr = libc.ptrace(16, prod_proc.pid, 0, 0)
            assert pr == -1 and ctypes.get_errno() == errno.EPERM
        finally:
            prod_proc.kill()
            prod_proc.wait(timeout=5)
    finally:
        for s in (sid, obs_sid, prod_sid):
            for ext in (".ses", ".log"):
                p = Path("/tmp/strata-dev-sessions") / f"{s}{ext}"
                if p.exists():
                    p.unlink()
