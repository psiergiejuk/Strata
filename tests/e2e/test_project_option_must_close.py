from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    src_path = str(ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=cwd or ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_strata_toml_project_workflow_new_test_build_run_clean(tmp_path: Path) -> None:
    proj = tmp_path / "demo_proj"
    r_new = _run_cli("new", str(proj))
    assert r_new.returncode == 0, r_new.stderr + r_new.stdout
    assert (proj / "strata.toml").is_file()
    assert (proj / "main.core").is_file()

    # Run test, build, run, verify, clean INSIDE proj with ZERO file arguments!
    r_test = _run_cli("test", "--json", cwd=proj)
    assert r_test.returncode == 0, r_test.stderr + r_test.stdout
    assert json.loads(r_test.stdout)["ok"] is True

    r_build = _run_cli("build", "--json", cwd=proj)
    assert r_build.returncode == 0, r_build.stderr + r_build.stdout
    bdata = json.loads(r_build.stdout)
    assert bdata["ok"] is True
    out_bin = Path(bdata["artifacts"][0]["path"])
    assert out_bin.is_file()
    assert out_bin.parent == proj / "build"

    r_run = _run_cli("run", cwd=proj)
    assert r_run.returncode == 0, r_run.stderr
    assert "Hello from demo_proj!" in r_run.stdout

    r_clean = _run_cli("clean", "--json", cwd=proj)
    assert r_clean.returncode == 0, r_clean.stderr
    cdata = json.loads(r_clean.stdout)
    assert cdata["ok"] is True
    assert cdata["removed"] is True
    assert not (proj / "build").exists()


def test_option_type_some_none_match_and_try_propagation(tmp_path: Path) -> None:
    src = tmp_path / "opt_demo.core"
    src.write_text(
        "fn find_even(x: i64) -> Option<i64> {\n"
        "    if (x & 1) == 0 {\n"
        "        return Some(x / 2)\n"
        "    }\n"
        "    return None\n"
        "}\n"
        "\n"
        "fn double_even(x: i64) -> Option<i64> {\n"
        "    half = find_even(x)?\n"
        "    return Some(half * 4)\n"
        "}\n"
        "\n"
        "a = 0\n"
        "match double_even(10) {\n"
        "    Some(v) { a = v }\n"
        "    None { a = -1 }\n"
        "}\n"
        "b = 0\n"
        "match double_even(7) {\n"
        "    Some(v) { b = v }\n"
        "    None { b = -99 }\n"
        "}\n"
        "print(a)\n"
        "print(b)\n"
        "exit(0)\n",
        encoding="utf-8",
    )
    r = _run_cli("run", str(src))
    assert r.returncode == 0, r.stderr + r.stdout
    assert r.stdout.strip().splitlines() == ["20", "-99"]


def test_must_close_resource_contract_rejects_leaks_and_allows_defer_or_return(tmp_path: Path) -> None:
    # 1. Leaked handle must fail at compile time with E2002
    leak = tmp_path / "leak.core"
    leak.write_text(
        "@must_close\n"
        "fn open_res() -> i64 { return 42 }\n"
        "fn close_res(h: i64) -> i64 { return h }\n"
        "fn bad() -> i64 {\n"
        "    h = open_res()\n"
        "    return 0\n"
        "}\n"
        "exit(bad())\n",
        encoding="utf-8",
    )
    r_leak = _run_cli("check", "--json", str(leak))
    assert r_leak.returncode != 0
    err = json.loads(r_leak.stdout)
    assert err["ok"] is False
    assert err["code"] == "E2002"
    assert "never closed or returned" in err["message"]

    # 2. Properly closed via defer OR returned to caller passes cleanly
    safe = tmp_path / "safe.core"
    safe.write_text(
        "@must_close\n"
        "fn open_res() -> i64 { return 42 }\n"
        "fn close_res(h: i64) -> i64 { return 0 }\n"
        "@must_close\n"
        "fn forward_res() -> i64 {\n"
        "    h = open_res()\n"
        "    return h\n"
        "}\n"
        "fn good() -> i64 {\n"
        "    h = forward_res()\n"
        "    defer close_res(h)\n"
        "    return h\n"
        "}\n"
        "exit(good())\n",
        encoding="utf-8",
    )
    r_safe = _run_cli("run", str(safe))
    assert r_safe.returncode == 42, r_safe.stderr + r_safe.stdout
