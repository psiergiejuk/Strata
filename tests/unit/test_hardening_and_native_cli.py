"""Tests for PE64 hardening, per-string Shield keys, Stage 2 standalone intrinsics,
INT64_MIN safety, and zero-Python native CLI tool delegation.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

import strata.cli as cli_mod
from strata.backend.pe64 import _build_rdata_section, _select_active_imports, emit_pe64
from strata.pipeline import compile_all_layers, compile_to_elf64

REPO_ROOT = Path(__file__).resolve().parents[2]
STRATAC_SRC = REPO_ROOT / "compiler" / "stratac.core"


def _build_stratac2(out_dir: Path) -> Path:
    s0 = out_dir / "stratac0"
    s1 = out_dir / "stratac1"
    s2 = out_dir / "stratac2"
    elf = compile_to_elf64(
        STRATAC_SRC.read_text(encoding="utf-8"),
        filename=STRATAC_SRC.name,
        base_dir=STRATAC_SRC.parent,
        target="linux-x86_64",
    )
    s0.write_bytes(elf)
    s0.chmod(0o755)
    subprocess.run([str(s0), str(STRATAC_SRC), str(s1)], check=True)
    subprocess.run([str(s1), str(STRATAC_SRC), str(s2)], check=True)
    assert s1.read_bytes() == s2.read_bytes()
    return s2


def test_pe64_aslr_flags_and_case_insensitive_dll_and_iat_no_clobber() -> None:
    # Case-insensitive merge: "kernel32.dll" merges into canonical "KERNEL32.dll"
    active = _select_active_imports(
        {".iat.CloseHandle", ".iat.kernel32.dll!GetTickCount64", ".iat.OTHER.dll!CloseHandle"}
    )
    dll_names = [name for name, _ in active]
    assert dll_names == ["KERNEL32.dll", "OTHER.dll"]
    k32_funcs = dict(active)["KERNEL32.dll"]
    assert "CloseHandle" in k32_funcs and "GetTickCount64" in k32_funcs

    # Canonical built-in .iat.CloseHandle must NOT be overwritten by OTHER.dll!CloseHandle
    _, sym_rvas, _, _, _, _ = _build_rdata_section(
        0x2000,
        [],
        needed_symbols={".iat.CloseHandle", ".iat.kernel32.dll!GetTickCount64", ".iat.OTHER.dll!CloseHandle"},
    )
    assert sym_rvas[".iat.CloseHandle"] == sym_rvas[".iat.KERNEL32.dll!CloseHandle"]
    assert sym_rvas[".iat.CloseHandle"] != sym_rvas[".iat.OTHER.dll!CloseHandle"]

    # Case-insensitive reloc lookup succeeds in emit_pe64 (48 8b 05 <disp32>; c3)
    text = b"\xFF\x15\x00\x00\x00\x00\xC3"
    pe = emit_pe64(text, [], [], [(2, ".iat.kernel32.dll!GetTickCount64")])
    e_lfanew = struct.unpack_from("<I", pe, 0x3C)[0]
    dll_chars = struct.unpack_from("<H", pe, e_lfanew + 24 + 70)[0]
    assert dll_chars == 0x0160  # NX_COMPAT | DYNAMIC_BASE | HIGH_ENTROPY_VA


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 ELF execution")
def test_shield_protect_uses_deterministic_per_string_xor_keys(tmp_path: Path) -> None:
    src = 'print("ALPHA_SECRET_111")\nprint("BETA_SECRET_222")\n'
    c1_a = compile_all_layers(src, filename="s.core", target="linux-x86_64", protect=True)["core1"]
    c1_b = compile_all_layers(src, filename="s.core", target="linux-x86_64", protect=True)["core1"]
    keys = [
        ins["value"]
        for ins in c1_a["instructions"]
        if ins.get("node") == "MovImm" and ins.get("dst") == "rdx" and 0 < ins["value"] < 256
    ]
    assert len(keys) >= 2
    assert all(k != 0 for k in keys)
    # Deterministic across compilations
    assert c1_a["rodata"] == c1_b["rodata"]
    # Different strings must not all share the old hardcoded 0x5A key
    assert not all(k == 0x5A for k in keys)

    elf = compile_to_elf64(src, filename="s.core", target="linux-x86_64", protect=True)
    assert b"ALPHA_SECRET_111" not in elf
    assert b"BETA_SECRET_222" not in elf
    exe = tmp_path / "shield_bin"
    exe.write_bytes(elf)
    exe.chmod(0o755)
    run = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
    assert run.stdout == "ALPHA_SECRET_111\nBETA_SECRET_222\n"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 ELF execution")
def test_stage2_standalone_atomic_store_and_int64_min_repl(tmp_path: Path) -> None:
    stratac2 = _build_stratac2(tmp_path)
    prog = tmp_path / "standalone.core"
    prog.write_text(
        """
p = __sys_shm_alloc(4096)
__atomic_store(p, 123456789)
v = __atomic_load(p)
m = -9223372036854775807 - 1
print("v={v} m={m}")
__sys_shm_free(p, 4096)
""",
        encoding="utf-8",
    )
    out = tmp_path / "standalone"
    subprocess.run([str(stratac2), str(prog), str(out)], check=True)
    r = subprocess.run([str(out)], capture_output=True, text=True, check=True)
    assert r.stdout == "v=123456789 m=-9223372036854775808\n"

    repl_in = "\n".join(
        [
            "m = -9223372036854775807 - 1",
            "m / -1",
            "m % -1",
            "m / 0",
            "m % 0",
            "m / 2",
            "exit",
        ]
    ) + "\n"
    rr = subprocess.run([str(stratac2), "--repl"], input=repl_in, capture_output=True, text=True, check=True)
    assert "=> -9223372036854775808 " in rr.stdout
    assert rr.stdout.count("repl: integer overflow (INT64_MIN / -1)") == 2
    assert rr.stdout.count("repl: division by zero") == 2
    assert "=> -4611686018427387904 " in rr.stdout


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 native toolchain")
def test_native_cli_cache_and_zero_python_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1) _resolve_native_stratac caches compiled stratac by SHA-256
    fake_cache = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(fake_cache))
    calls = 0
    real_compile = cli_mod.compile_to_elf64

    def counting_compile(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_compile(*args, **kwargs)

    # Bypass repo build/stratac so we specifically test the SHA-256 cache path
    fake_root = tmp_path / "repo"
    fake_root.mkdir()
    monkeypatch.setattr(cli_mod, "compile_to_elf64", counting_compile)
    p1 = cli_mod._resolve_native_stratac(fake_root, STRATAC_SRC)
    p2 = cli_mod._resolve_native_stratac(fake_root, STRATAC_SRC)
    assert p1 == p2 and p1.is_file()
    assert calls == 1

    # 2) Build native strata-pack and strata-exec via stratac2 and exercise CLI delegation
    stratac2 = p1
    bdir = REPO_ROOT / "build"
    created_build = not bdir.exists()
    existed_exec = (bdir / "strata-exec").exists()
    existed_pack = (bdir / "strata-pack").exists()
    try:
        bdir.mkdir(exist_ok=True)
        if not existed_exec:
            subprocess.run([str(stratac2), str(REPO_ROOT / "tools" / "strata_exec.core"), str(bdir / "strata-exec")], check=True)
        if not existed_pack:
            subprocess.run([str(stratac2), str(REPO_ROOT / "tools" / "strata_pack.core"), str(bdir / "strata-pack")], check=True)

        # Sign via native strata-pack (--json), verify via strata verify-sig (--json)
        sample = tmp_path / "sample.bin"
        sample.write_bytes(b"\x7fELFdemo-payload")
        env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
        s_proc = subprocess.run(
            [sys.executable, "-m", "strata.cli", "sign", "--json", str(sample)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        s_json = json.loads(s_proc.stdout)
        assert s_json["ok"] is True and s_json["command"] == "sign"
        v_proc = subprocess.run(
            [sys.executable, "-m", "strata.cli", "verify-sig", "--json", str(sample)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(v_proc.stdout)["ok"] is True

        # Build universal SUEF v1 and execute via native strata-exec
        src = tmp_path / "hi.core"
        src.write_text('print("from-suef")\nexit(0)\n', encoding="utf-8")
        u_exe = tmp_path / "hi_uni.exe"
        subprocess.run(
            [sys.executable, "-m", "strata.cli", "build", "--target", "universal-x86_64", str(src), "-o", str(u_exe)],
            cwd=str(REPO_ROOT),
            env=env,
            check=True,
        )
        ex_proc = subprocess.run(
            [sys.executable, "-m", "strata.cli", "exec", str(u_exe)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert ex_proc.stdout == "from-suef\n"
    finally:
        if not existed_exec and (bdir / "strata-exec").exists():
            (bdir / "strata-exec").unlink()
        if not existed_pack and (bdir / "strata-pack").exists():
            (bdir / "strata-pack").unlink()
        if created_build and bdir.exists() and not any(bdir.iterdir()):
            shutil.rmtree(bdir)
