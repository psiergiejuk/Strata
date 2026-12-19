from __future__ import annotations

from pathlib import Path

from strata.pipeline import compile_all_layers
from strata.xray.printer import render_xray_all

SNAPSHOT_DIR = Path(__file__).parent / "snapshots"


def test_xray_all_matches_golden_snapshot_for_exit42():
    layers = compile_all_layers("exit(42)\n", filename="main.core")
    actual = render_xray_all(layers)
    expected = (SNAPSHOT_DIR / "exit42.xray.txt").read_text(encoding="utf-8")
    assert actual == expected


def test_xray_all_matches_golden_snapshot_for_hello():
    layers = compile_all_layers('print("Hello, STRATA!")\n', filename="hello.core")
    actual = render_xray_all(layers)
    expected = (SNAPSHOT_DIR / "hello.xray.txt").read_text(encoding="utf-8")
    assert actual == expected


def test_xray_all_matches_golden_snapshot_for_arith():
    layers = compile_all_layers("x = 2 + 3 * 4\nexit(x)\n", filename="arith.core")
    actual = render_xray_all(layers)
    expected = (SNAPSHOT_DIR / "arith.xray.txt").read_text(encoding="utf-8")
    assert actual == expected


def test_xray_renders_simd_vectorization_and_rejection_diagnostics():
    vec_src = (
        "table s[16] {\n  temp: i64\n  limit: i64\n}\n"
        "a = s.count(temp > limit)\nexit(a)\n"
    )
    vec_xray = render_xray_all(compile_all_layers(vec_src, filename="vec.core"))
    assert "[SIMD Diagnostics]" in vec_xray
    assert "VECTORIZED (AVX2 4x i64)" in vec_xray
    assert "@readonly" in vec_xray
    assert "@noalias" in vec_xray

    small_src = (
        "table s[3] {\n  temp: i64\n  limit: i64\n}\n"
        "a = s.count(temp > limit)\nexit(a)\n"
    )
    small_xray = render_xray_all(compile_all_layers(small_src, filename="small.core"))
    assert "[SIMD Diagnostics]" in small_xray
    assert "REJECTED" in small_xray
    assert "rows=3 < vector_width(4)" in small_xray
