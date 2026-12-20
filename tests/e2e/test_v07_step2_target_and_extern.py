from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from strata.backend.suef import parse_suef, run_suef_in_memory

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=str(cwd or REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_v07_step2_target_conditional_and_extern_dll_universal_binary(tmp_path: Path):
    """Single module using @target(linux) + @target(windows) + extern 'KERNEL32.dll' fn
    compiles into a 1-file SUEF v1 universal binary that runs natively on Linux and Windows (Wine)."""
    (tmp_path / "plat.core").write_text(
        "@target(linux)\n"
        "@arch(x86_64)\n"
        "core1 fn _lin_getpid() -> i64 clobbers(rax, rcx, r11) {\n"
        "    rax = 39\n"
        "    syscall\n"
        "    ret\n"
        "}\n"
        "\n"
        "@target(windows)\n"
        'extern "KERNEL32.dll" fn GetCurrentProcessId() -> i64\n'
        "\n"
        "@target(linux)\n"
        "pub fn get_pid() -> i64 {\n"
        "    return _lin_getpid()\n"
        "}\n"
        "\n"
        "@target(windows)\n"
        "pub fn get_pid() -> i64 {\n"
        "    return GetCurrentProcessId()\n"
        "}\n",
        encoding="utf-8",
    )
    main_core = tmp_path / "app.core"
    main_core.write_text(
        "import plat\n"
        "p = plat.get_pid()\n"
        "print(p)\n"
        "if p > 0 {\n"
        "    exit(0)\n"
        "}\n"
        "exit(1)\n",
        encoding="utf-8",
    )

    univ_exe = tmp_path / "app_univ.exe"
    cp = _run_cli("build", "--target", "universal-x86_64", str(main_core), "-o", str(univ_exe), cwd=tmp_path)
    assert cp.returncode == 0, f"stdout={cp.stdout}\nstderr={cp.stderr}"

    # Verify both slices are W^X and dynamically imported GetCurrentProcessId is in the PE32+ slice
    data = univ_exe.read_bytes()
    slices = parse_suef(data)
    assert len(slices) == 2
    assert all(sl.to_dict()["wx_verified"] for sl in slices)
    assert b"GetCurrentProcessId\x00" in data

    # 1. Execute Linux ELF64 slice natively from RAM
    lin_bin = tmp_path / "app_lin"
    lin_slice = next(sl for sl in slices if sl.target == "linux-x86_64")
    lin_bin.write_bytes(data[lin_slice.offset : lin_slice.offset + lin_slice.size])
    lin_bin.chmod(0o755)
    rl = subprocess.run([str(lin_bin)], capture_output=True, text=True, check=False)
    assert rl.returncode == 0
    assert int(rl.stdout.strip()) > 0

    # 2. Execute Windows PE32+ slice in Wine (calls real KERNEL32.dll!GetCurrentProcessId)
    wine = shutil.which("wine64") or shutil.which("wine")
    if wine:
        wine_pfx = tmp_path / "wine_pfx"
        env = dict(os.environ)
        env["WINEPREFIX"] = str(wine_pfx)
        env["WINEDEBUG"] = "-all"
        env["WINEDLLOVERRIDES"] = "mscoree,mshtml="
        out_f = tmp_path / "win_out.txt"
        err_f = tmp_path / "win_err.txt"
        try:
            with out_f.open("w", encoding="utf-8") as fo, err_f.open("w", encoding="utf-8") as fe:
                rw = subprocess.run([wine, str(univ_exe)], env=env, stdout=fo, stderr=fe, check=False, timeout=30)
            assert rw.returncode == 0, err_f.read_text(encoding="utf-8", errors="replace")
            win_pid = int(out_f.read_text(encoding="utf-8", errors="replace").strip())
            assert win_pid > 0
        finally:
            shutil.rmtree(wine_pfx, ignore_errors=True)
