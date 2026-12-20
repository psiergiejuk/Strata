from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from strata.backend.pe64 import STRATA_UNIVERSAL_MAGIC
from strata.backend.suef import pack_suef
from strata.pipeline import compile_to_elf64

ROOT = Path(__file__).resolve().parents[2]


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    src_path = str(ROOT / "src")
    env["PYTHONPATH"] = f"{src_path}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_path
    return subprocess.run(
        [sys.executable, "-m", "strata.cli", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_native_strata_pack_unit_tests_and_verify() -> None:
    res = _run_cli("test", "--json", "tools/strata_pack.core")
    assert res.returncode == 0, res.stderr + res.stdout
    data = json.loads(res.stdout)
    assert data["ok"] is True
    assert data["tests"]["passed"] == 2
    assert data["mutations"][0]["mutation_score"] == 100.0

    ver = _run_cli("verify", "--json", "tools/strata_pack.core")
    assert ver.returncode == 0, ver.stderr + ver.stdout
    rep = json.loads(ver.stdout)
    assert rep["passed"] is True
    assert rep["wx_elf64"]["passed"] is True
    assert rep["wx_elf64"]["rwx_segments"] == 0


def test_native_strata_pack_suef_byte_identical_and_hmac_cross_compat(tmp_path: Path) -> None:
    packer = tmp_path / "strata-pack"
    loader = tmp_path / "strata-exec"
    assert _run_cli("build", "tools/strata_pack.core", "-o", str(packer)).returncode == 0
    assert _run_cli("build", "tools/strata_exec.core", "-o", str(loader)).returncode == 0
    assert packer.stat().st_size < 32768

    # 1. Build standalone Linux ELF64 and Windows PE32+ (with STRATA\x01\x00 universal magic)
    src = 'print("NATIVE PACK OK")\nexit(0)\n'
    elf_bytes = compile_to_elf64(src, filename="demo.core", target="linux-x86_64")
    univ_ref = compile_to_elf64(src, filename="demo.core", target="universal-x86_64")
    # Extract outer PE32+ slice from universal binary (verified by Python)
    pe_len = len(univ_ref) - len(elf_bytes)  # we get exact PE size from strata inspect
    ref_path = tmp_path / "ref_univ.exe"
    ref_path.write_bytes(univ_ref)
    insp = json.loads(_run_cli("inspect", "--json", str(ref_path)).stdout)
    pe_slice = next(s for s in insp["slices"] if s["target"] == "windows-x86_64")
    pe_bytes = univ_ref[0 : pe_slice["size"]]
    assert pe_bytes[0x40:0x48] == STRATA_UNIVERSAL_MAGIC

    pe_file = tmp_path / "app_win.exe"
    elf_file = tmp_path / "app_lin"
    out_univ = tmp_path / "native_packed.exe"
    pe_file.write_bytes(pe_bytes)
    elf_file.write_bytes(elf_bytes)

    # 2. Pack via native zero-Python strata-pack and assert BYTE-FOR-BYTE identity with Python pack_suef!
    pk = subprocess.run([str(packer), "pack", str(pe_file), str(elf_file), str(out_univ)], capture_output=True, text=True)
    assert pk.returncode == 0, pk.stderr + pk.stdout
    pk_json = json.loads(pk.stdout)
    assert pk_json["schema_version"] == "1.0"
    assert pk_json["ok"] is True
    assert pk_json["command"] == "pack"

    py_packed = pack_suef(pe_bytes, {"linux-x86_64": elf_bytes})
    assert out_univ.read_bytes() == py_packed

    # 3. Execute the native-packed SUEF binary using native strata-exec (100% zero Python!)
    ex = subprocess.run([str(loader), str(out_univ)], capture_output=True, text=True)
    assert ex.returncode == 0, ex.stderr + ex.stdout
    assert "NATIVE PACK OK" in ex.stdout

    # 4. Sign via native strata-pack sign -> verify with BOTH Python CLI and native strata-pack verify-sig
    sg = subprocess.run([str(packer), "sign", str(out_univ), "my-secret-key"], capture_output=True, text=True)
    assert sg.returncode == 0, sg.stderr + sg.stdout
    sg_json = json.loads(sg.stdout)
    assert sg_json["ok"] is True
    assert sg_json["command"] == "sign"

    py_ver = _run_cli("verify-sig", "--json", str(out_univ), "--key", "my-secret-key")
    assert py_ver.returncode == 0, py_ver.stderr + py_ver.stdout
    assert json.loads(py_ver.stdout)["ok"] is True

    nat_ver = subprocess.run([str(packer), "verify-sig", str(out_univ), "my-secret-key"], capture_output=True, text=True)
    assert nat_ver.returncode == 0, nat_ver.stderr + nat_ver.stdout
    assert json.loads(nat_ver.stdout)["ok"] is True

    # 5. Wrong key or tampered binary must be rejected
    bad_key = subprocess.run([str(packer), "verify-sig", str(out_univ), "wrong-key"], capture_output=True, text=True)
    assert bad_key.returncode != 0
    assert json.loads(bad_key.stderr)["ok"] is False
