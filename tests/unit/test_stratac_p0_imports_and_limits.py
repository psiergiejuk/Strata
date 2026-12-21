"""Regression tests for Stage 2 stratac P0 fixes:
- resolving `import std.*` relative to compiler executable dir from any cwd
- hard error on missing imported module (no silent no-op)
- clean compile error (no SIGSEGV) on unsupported cross-module member access/store
- raised static compiler limits (`fns[1024]`, > 256 functions in one binary)
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STRATAC = ROOT / "build" / "stratac"


def _ensure_stratac() -> None:
    assert STRATAC.exists(), "build/stratac must exist (run make bootstrap)"


def test_import_std_from_external_cwd(tmp_path: Path) -> None:
    _ensure_stratac()
    src = tmp_path / "ext_std.core"
    out = tmp_path / "ext_std"
    src.write_text(
        "import std.sys\n"
        "buf b1[64]\n"
        "fn bp() -> i64 {\n"
        "    sl = b1[0..64]\n"
        "    p = sys.slice_ptr(sl)\n"
        "    return p\n"
        "}\n"
        "p = bp()\n"
        "if p <= 64 { exit(10) }\n"
        "print(1)\n",
        encoding="utf-8",
    )
    r = subprocess.run([str(STRATAC), str(src), str(out)], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr + r.stdout
    run = subprocess.run([str(out)], cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr + run.stdout
    assert run.stdout.strip() == "1"


def test_missing_import_fails_loudly(tmp_path: Path) -> None:
    _ensure_stratac()
    src = tmp_path / "miss.core"
    out = tmp_path / "miss"
    src.write_text("import does.not.exist\nprint(1)\n", encoding="utf-8")
    r = subprocess.run([str(STRATAC), str(src), str(out)], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 1
    assert "cannot find imported module" in r.stderr
    assert not out.exists()


def test_cross_module_double_dot_errors_cleanly(tmp_path: Path) -> None:
    _ensure_stratac()
    (tmp_path / "m_tbl.core").write_text("table pst[2] { has_toml: i64 }\n", encoding="utf-8")
    src = tmp_path / "use_tbl.core"
    src.write_text(
        "import m_tbl\n"
        "fn f(p: i64) -> i64 {\n"
        "    x = m_tbl.pst.has_toml[p]\n"
        "    m_tbl.pst.has_toml[p] = 1\n"
        "    return x\n"
        "}\n",
        encoding="utf-8",
    )
    r = subprocess.run([str(STRATAC), "--check", str(src)], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 1
    assert "unsupported member access" in r.stderr
    assert "unsupported member store" in r.stderr


def test_compiler_handles_over_256_functions(tmp_path: Path) -> None:
    _ensure_stratac()
    lines = [f"fn f_{i}() -> i64 {{ return {i} }}" for i in range(320)]
    lines.append("print(f_0() + f_255() + f_319())")
    src = tmp_path / "many_fns.core"
    out = tmp_path / "many_fns"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    r = subprocess.run([str(STRATAC), str(src), str(out)], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr + r.stdout
    run = subprocess.run([str(out)], cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr + run.stdout
    assert run.stdout.strip() == str(0 + 255 + 319)
