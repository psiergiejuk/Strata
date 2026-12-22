"""Tests for std.fmt, SliceSub parity (Stage 0 == Stage 2), stratac bug fixes, and native project.py port."""

import json
import os
import pathlib
import subprocess

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
STRATA = str(REPO_ROOT / "build" / "strata")
STRATAC = str(REPO_ROOT / "build" / "stratac")


def _py_env() -> dict[str, str]:
    env = os.environ.copy()
    env["STRATA_PYTHON"] = "1"
    return env


def test_stratac_no_sys_time_collision_on_10char_underscore_t_fn(tmp_path: pathlib.Path) -> None:
    """Regression: `_load_toml` / `_load_tomX` must NEVER be hijacked as `__sys_time()`."""
    src = tmp_path / "t.core"
    exe = tmp_path / "t"
    src.write_text(
        "fn _load_toml() -> i64 {\n"
        "    return 42\n"
        "}\n"
        "fn _exec_test() -> i64 {\n"
        "    return 99\n"
        "}\n"
        "print(_load_toml())\n"
        "print(_exec_test())\n",
        encoding="utf-8",
    )
    subprocess.run([STRATAC, str(src), str(exe)], check=True)
    res = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
    assert res.stdout == "42\n99\n"


def test_stratac_large_top_level_frame_no_stack_overwrite(tmp_path: pathlib.Path) -> None:
    """Regression: >260 top-level variables must not overflow the old fixed 2048 B main frame."""
    lines = [f"v{i} = {i + 1}" for i in range(320)]
    lines.append("print(v0)")
    lines.append("print(v150)")
    lines.append("print(v319)")
    src = tmp_path / "bigframe.core"
    exe = tmp_path / "bigframe"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run([STRATAC, str(src), str(exe)], check=True)
    res = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
    assert res.stdout == "1\n151\n320\n"


def test_std_fmt_and_slicesub_parity_stage0_and_stage2(tmp_path: pathlib.Path) -> None:
    src = tmp_path / "fmt_parity.core"
    src.write_text(
        "import std.fmt\n"
        "import std.sys\n"
        "buf out[128]\n"
        "buf envb[256]\n"
        "buf small[8]\n"
        "sl = out[0..128]\n"
        "op = sys.slice_ptr(sl)\n"
        "pos = 0\n"
        'pos = fmt.put_str(op, 128, pos, "size=")\n'
        "pos = fmt.put_i64(op, 128, pos, 134217728)\n"
        'pos = fmt.put_str(op, 128, pos, " neg=")\n'
        "pos = fmt.put_i64(op, 128, pos, -42)\n"
        'pos = fmt.put_str(op, 128, pos, " zero=")\n'
        "pos = fmt.put_i64(op, 128, pos, 0)\n"
        "n = fmt.finish_cstr(op, 128, pos)\n"
        "print(n)\n"
        'print(fmt.cstr_eq_str(op, "size=134217728 neg=-42 zero=0"))\n'
        "print(fmt.cstr_len(op, 128))\n"
        "print(fmt.cstr_eq(op, op, 128))\n"
        "sp = sys.slice_ptr(small[0..8])\n"
        'sp_pos = fmt.put_str(sp, 8, 0, "abcdefghijkl")\n'
        "sn = fmt.finish_cstr(sp, 8, sp_pos)\n"
        "print(sn)\n"
        'print(fmt.cstr_eq_str(sp, "abcdefg"))\n'
        "p0 = sys.slice_ptr(out[0..128])\n"
        "p4 = sys.slice_ptr(out[4..128])\n"
        "print(p0 - op)\n"
        "print(p4 - op)\n"
        'el = fmt.read_env("HOME", sys.slice_ptr(envb[0..256]), 256)\n'
        "ok_env = 0\n"
        "if el > 0 { ok_env = 1 }\n"
        "print(ok_env)\n"
        'print(fmt.read_env("NO_SUCH_VAR_STRATA_XYZ", sys.slice_ptr(envb[0..256]), 256))\n',
        encoding="utf-8",
    )
    exe_s2 = tmp_path / "fmt_s2"
    exe_s0 = tmp_path / "fmt_s0"
    subprocess.run([STRATAC, str(src), str(exe_s2)], check=True)
    r_s2 = subprocess.run([str(exe_s2)], capture_output=True, text=True, check=True)
    subprocess.run([STRATA, "build", str(src), "-o", str(exe_s0)], env=_py_env(), check=True)
    r_s0 = subprocess.run([str(exe_s0)], capture_output=True, text=True, check=True)
    expected = "29\n1\n29\n1\n7\n1\n0\n4\n1\n-1\n"
    assert r_s2.stdout == expected
    assert r_s0.stdout == expected


def test_native_project_manifest_parent_lookup_and_package_error(tmp_path: pathlib.Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.core").write_text('print("hello-native")\n', encoding="utf-8")

    # 1. [package] rejected natively on all commands (zero Python)
    (tmp_path / "strata.toml").write_text('[package]\nname = "demo"\nentry = "src/main.core"\n', encoding="utf-8")
    no_py = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    for args in (["build"], ["build", "--native"], ["run"], ["test"], ["clean"], ["project"], ["dev", "status"]):
        r = subprocess.run([STRATA, *args], cwd=tmp_path, capture_output=True, text=True, env=no_py)
        assert r.returncode == 1, args
        assert "uses [package], expected [project]" in r.stderr, (args, r.stderr)
        assert "Traceback" not in r.stderr, (args, r.stderr)

    # 2. Full [project] + [build] + [quality] discovered from nested src/ subdir
    (tmp_path / "strata.toml").write_text(
        "[project]\n"
        'name = "myapp"\n'
        'version = "1.2.3"\n'
        'entry = "src/main.core"\n\n'
        "[build]\n"
        'target = "linux-x86_64"  # inline comment\n'
        'output_dir = "out"\n'
        "protect = true\n"
        "debug = false\n\n"
        "[quality]\n"
        "min_mutate_score = 80\n",
        encoding="utf-8",
    )
    rp = subprocess.run([STRATA, "project", "--json"], cwd=tmp_path / "src", capture_output=True, text=True, env=no_py, check=True)
    data = json.loads(rp.stdout)
    assert data["ok"] is True and data["engine"] == "native"
    assert data["manifest"] == "../strata.toml"
    assert data["name"] == "myapp" and data["version"] == "1.2.3"
    assert data["entry"] == "../src/main.core"
    assert data["output_dir"] == "../out"
    assert data["protect"] is True and data["debug"] is False
    assert data["min_mutate_score"] == 80

    rr = subprocess.run([STRATA, "run"], cwd=tmp_path / "src", capture_output=True, text=True, env=no_py, check=True)
    assert rr.stdout.strip() == "hello-native"

    rb = subprocess.run([STRATA, "build"], cwd=tmp_path / "src", capture_output=True, text=True, env=no_py, check=True)
    assert rb.returncode == 0
    built = tmp_path / "out" / "myapp"
    assert built.is_file()
    rb_run = subprocess.run([str(built)], capture_output=True, text=True, check=True)
    assert rb_run.stdout.strip() == "hello-native"

    for sub in ("status", "check", "project"):
        rd = subprocess.run([STRATA, "dev", sub, "--json"], cwd=tmp_path / "src", capture_output=True, text=True, env=no_py, check=True)
        d = json.loads(rd.stdout)
        assert d["ok"] is True and d["engine"] == "native"
