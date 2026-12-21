"""Regressions for Stage 2 compiler bugs #13 (multiline else) and #14 (comma-separated table fields)."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STRATAC = ROOT / "build" / "stratac"


def test_multiline_else_does_not_close_function(tmp_path: Path) -> None:
    """`}\\nelse {` inside a function must remain part of parse_if()."""
    src = tmp_path / "ml_else.core"
    exe = tmp_path / "ml_else"
    src.write_text(
        "fn classify(n: i64) -> i64 {\n"
        "    if n > 0 {\n"
        "        return 10\n"
        "    }\n"
        "    else {\n"
        "        return 20\n"
        "    }\n"
        "}\n"
        "print(classify(5) + classify(-1))\n",
        encoding="utf-8",
    )
    c = subprocess.run([str(STRATAC), str(src), str(exe)], capture_output=True, text=True)
    assert c.returncode == 0, f"{c.stdout}\n{c.stderr}"
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, f"{r.stdout}\n{r.stderr}"
    assert r.stdout.strip() == "30"


def test_single_line_table_with_commas(tmp_path: Path) -> None:
    """Single-line `table T[N] { x: i64, y: i64, ... }` must skip comma separators."""
    src = tmp_path / "tbl_comma.core"
    exe = tmp_path / "tbl_comma"
    src.write_text(
        "table hits[16] { x: i64, y: i64, w: i64, h: i64, act: i64, arg: i64 }\n"
        "fn put(i: i64, a: i64, b: i64) {\n"
        "    hits.x[i] = 1\n"
        "    hits.y[i] = 2\n"
        "    hits.w[i] = 3\n"
        "    hits.h[i] = 4\n"
        "    hits.act[i] = a\n"
        "    hits.arg[i] = b\n"
        "}\n"
        "put(0, 55, 77)\n"
        "print(hits.act[0] * 100 + hits.arg[0])\n",
        encoding="utf-8",
    )
    c = subprocess.run([str(STRATAC), str(src), str(exe)], capture_output=True, text=True)
    assert c.returncode == 0, f"{c.stdout}\n{c.stderr}"
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0, f"{r.stdout}\n{r.stderr}"
    assert r.stdout.strip() == "5577"
