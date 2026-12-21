"""M4 tests: atomic W^X __sys_wx_exec primitive and native stratac --repl (zero VM, zero libc)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from strata.cli import main as cli_main
from strata.pipeline import compile_all_layers, compile_to_elf64

REPO_ROOT = Path(__file__).resolve().parents[2]
STRATAC_SRC = REPO_ROOT / "compiler" / "stratac.core"


def _build_stratac2(tmp_path: Path) -> Path:
    s0 = tmp_path / "stratac0"
    s1 = tmp_path / "stratac1"
    s2 = tmp_path / "stratac2"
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
    assert s1.read_bytes() == s2.read_bytes(), "Stage 1 and Stage 2 stratac must reach fixed point"
    return s2


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 ELF execution")
def test_sys_wx_exec_stage0_and_stage2_parity_and_validation(tmp_path: Path) -> None:
    stratac2 = _build_stratac2(tmp_path)
    prog = tmp_path / "wx_check.core"
    # Native function: mov rax, rdi; shl rax, 1; add rax, 5; ret
    # 48 89 f8 48 d1 e0 48 83 c0 05 c3 -> two little-endian qwords
    q0 = int.from_bytes(bytes([0x48, 0x89, 0xF8, 0x48, 0xD1, 0xE0, 0x48, 0x83]), "little", signed=True)
    q1 = int.from_bytes(bytes([0xC0, 0x05, 0xC3, 0x00, 0x00, 0x00, 0x00, 0x00]), "little", signed=True)
    prog.write_text(
        f"""
p = __sys_shm_alloc(4096)
d0 = __atomic_store(p, {q0})
d1 = __atomic_store(p + 8, {q1})
ok = __sys_wx_exec(p, 4096, 18)
bad_null = __sys_wx_exec(0, 4096, 0)
bad_neg_ptr = __sys_wx_exec(-4096, 4096, 0)
bad_align_ptr = __sys_wx_exec(p + 1, 4096, 0)
bad_zero_sz = __sys_wx_exec(p, 0, 0)
bad_align_sz = __sys_wx_exec(p, 100, 0)
bad_neg_sz = __sys_wx_exec(p, -4096, 0)
print("ok={{ok}}")
print("bads={{bad_null}},{{bad_neg_ptr}},{{bad_align_ptr}},{{bad_zero_sz}},{{bad_align_sz}},{{bad_neg_sz}}")
f0 = __sys_shm_free(p, 4096)
""",
        encoding="utf-8",
    )

    # Stage 0 binary
    bin0 = tmp_path / "wx_s0"
    bin0.write_bytes(compile_to_elf64(prog.read_text(encoding="utf-8"), filename=prog.name, target="linux-x86_64"))
    bin0.chmod(0o755)
    r0 = subprocess.run([str(bin0)], capture_output=True, text=True, check=True)

    # Stage 2 binary
    bin2 = tmp_path / "wx_s2"
    subprocess.run([str(stratac2), str(prog), str(bin2)], check=True)
    r2 = subprocess.run([str(bin2)], capture_output=True, text=True, check=True)

    expected = "ok=41\nbads=-1,-1,-1,-1,-1,-1\n"
    assert r0.stdout == expected
    assert r2.stdout == expected


def test_sys_wx_exec_windows_returns_minus_one_and_no_rwx() -> None:
    src = """
p = 4096
r = __sys_wx_exec(p, 4096, 0)
print(r)
"""
    core1 = compile_all_layers(src, filename="wx_win.core", target="windows-x86_64")["core1"]
    # Windows stub safely returns -1 without invoking mprotect or calling arbitrary memory
    assert any(
        ins.get("node") == "MovImm" and ins.get("value") == -1
        for ins in core1["instructions"]
    )
    pe = compile_to_elf64(src, filename="wx_win.core", target="windows-x86_64")
    assert pe[:2] == b"MZ"

    # Linux lowering uses strict RW -> RX (5) -> call -> RW (3), never RWX (7)
    core1_lin = compile_all_layers(src, filename="wx_lin.core", target="linux-x86_64")["core1"]
    prot_rdx = [
        ins.get("value")
        for ins in core1_lin["instructions"]
        if ins.get("node") == "MovImm" and ins.get("dst") == "rdx"
    ]
    assert 5 in prot_rdx and 3 in prot_rdx
    assert 7 not in prot_rdx


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 ELF execution")
def test_stratac2_native_repl_session(tmp_path: Path) -> None:
    stratac2 = _build_stratac2(tmp_path)
    script = "\n".join(
        [
            "2 + 3 * 4",
            "(2 + 3) * 4",
            "x = 10",
            "y = x * 3 + 7",
            "x += 5",
            "x -= 3",
            "x *= 4",
            "y % 10",
            "y / 0",
            "y % 0",
            "100 % 7",
            "-12 + 40",
            "(1 << 5) | 6",
            "(63 & 15) ^ 5",
            "64 >> 2",
            "if x > 40 { y + 1 } else { y - 1 }",
            "if x == 0 { 1 } else if x < 20 { 2 } else { 3 }",
            "0 and (1 / 0)",
            "1 or (1 / 0)",
            "not 0",
            "not 5",
            "5 == 5",
            "5 != 5",
            "3 < 4",
            "4 <= 4",
            "5 > 9",
            "5 >= 5",
            "total_score = x + y",
            "unknown_var + 1",
            "1 + * 2",
            "z += 1",
            ":vars",
            ":help",
            ":reset",
            ":vars",
            ":bogus",
            "quit",
        ]
    ) + "\n"
    res = subprocess.run([str(stratac2), "--repl"], input=script, capture_output=True, text=True, check=True)
    lines = res.stdout.splitlines()
    assert lines[0].startswith("STRATA W^X Native REPL")
    assert any(l.startswith("=> 14 ") for l in lines)
    assert any(l.startswith("=> 20 ") for l in lines)
    assert any(l.startswith("=> 10 ") for l in lines)
    assert any(l.startswith("=> 37 ") for l in lines)
    assert any(l.startswith("=> 15 ") for l in lines)
    assert any(l.startswith("=> 12 ") for l in lines)
    assert any(l.startswith("=> 48 ") for l in lines)
    assert any(l.startswith("=> 7 ") for l in lines)
    assert lines.count("repl: division by zero") == 2
    assert any(l.startswith("=> 2 ") for l in lines)
    assert any(l.startswith("=> 28 ") for l in lines)
    assert any(l.startswith("=> 38 ") for l in lines)
    assert any(l.startswith("=> 16 ") for l in lines)
    assert any(l.startswith("=> 3 ") for l in lines)
    assert any(l.startswith("=> 85 ") for l in lines)
    assert lines.count("repl: undefined variable") == 2
    assert "repl: syntax error" in lines
    assert "x = 48" in lines
    assert "y = 37" in lines
    assert "total_score = 85" in lines
    assert any(l.startswith("Commands: :vars") for l in lines)
    assert "repl: variables reset" in lines
    assert "(no variables)" in lines
    assert "repl: unknown command (try :help)" in lines


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x86-64 ELF execution")
def test_strata_cli_repl_entrypoint_and_no_rwx_maps(tmp_path: Path) -> None:
    stratac2 = _build_stratac2(tmp_path)
    # Verify running REPL process never holds an RWX mapping in /proc/<pid>/maps
    proc = subprocess.Popen(
        [str(stratac2), "--repl"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdout.readline()  # banner
    proc.stdin.write("val = 6 * 7\n")
    proc.stdin.flush()
    out_line = proc.stdout.readline()
    assert out_line.startswith("=> 42 ")
    maps = Path(f"/proc/{proc.pid}/maps").read_text(encoding="utf-8")
    assert "rwxp" not in maps, f"Unexpected RWX mapping found:\n{maps}"
    proc.stdin.write("exit\n")
    proc.stdin.flush()
    assert proc.wait(timeout=5) == 0

    # Verify `strata repl` CLI wrapper runs end-to-end
    r = subprocess.run(
        [sys.executable, "-m", "strata.cli", "repl"],
        input="21 * 2\nexit\n",
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        env={"PYTHONPATH": str(REPO_ROOT / "src"), "PATH": "/usr/bin:/bin"},
        check=True,
    )
    assert "=> 42 " in r.stdout
    assert callable(cli_main)
