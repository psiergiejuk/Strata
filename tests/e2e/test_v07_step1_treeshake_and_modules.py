from __future__ import annotations

from pathlib import Path

import pytest

from strata.ir.span import ModuleError
from strata.pipeline import compile_all_layers, compile_to_elf64

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_bfs_tree_shaking_drops_unused_std_functions_and_arenas(run_elf, tmp_path: Path):
    mod = tmp_path / "heavy_mod.core"
    mod.write_text(
        "buf unused_big[65536]\n"
        "fn used_fn(x: i64) -> i64 { return x + 1 }\n"
        "fn dead_fn(x: i64) -> i64 {\n"
        "    unused_big[0] = x\n"
        "    return unused_big[0]\n"
        "}\n",
        encoding="utf-8",
    )
    src = (
        "import std.string\n"
        "import heavy_mod\n"
        "a = string.is_digit('7')\n"
        "b = heavy_mod.used_fn(40)\n"
        "exit(a + b)\n"
    )
    layers = compile_all_layers(src, filename="ts_demo.core", base_dir=tmp_path)
    # Core 3 should contain ONLY the 2 actually called functions (not all 13 std.string fns or dead_fn!)
    c3_fns = {fn["name"] for fn in layers["core3"].get("functions", [])}
    assert c3_fns == {"std__string__is_digit", "heavy_mod__used_fn"}
    # unused_big buffer must be tree-shaken out completely (zero ArenaAlloc in Core 2!)
    assert not any(st.get("node") == "ArenaAlloc" for st in layers["core2"]["body"])

    proc = run_elf(compile_to_elf64(src, filename="ts_demo.core", base_dir=tmp_path), name="ts_demo")
    assert proc.returncode == 42


def test_module_prefix_no_collision_a_b_vs_a_slash_b(run_elf, tmp_path: Path):
    (tmp_path / "a_b.core").write_text("fn val() -> i64 { return 10 }\n", encoding="utf-8")
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.core").write_text("fn val() -> i64 { return 32 }\n", encoding="utf-8")

    src = (
        "import a_b\n"
        "import a.b\n"
        "exit(a_b.val() + b.val())\n"
    )
    proc = run_elf(compile_to_elf64(src, filename="no_coll.core", base_dir=tmp_path), name="no_coll")
    assert proc.returncode == 42


def test_module_exports_const_enum_struct_and_enforces_pub_fn(run_elf, tmp_path: Path):
    (tmp_path / "api.core").write_text(
        "const BASE = 10\n"
        "enum Mode { Fast, Safe }\n"
        "struct Pair {\n"
        "    x: i64\n"
        "    y: i64\n"
        "}\n"
        "fn _secret(v: i64) -> i64 { return v * 2 }\n"
        "@pure\n"
        "pub fn compute(v: i64) -> i64 { return _secret(v) + BASE }\n",
        encoding="utf-8",
    )

    ok_src = (
        "import api\n"
        "p = Pair(16, Mode.Safe)\n"
        "exit(api.compute(p.x) + p.y)\n"
    )
    # _secret(16) + 10 + 1 = 32 + 10 + 1 = 43
    proc = run_elf(compile_to_elf64(ok_src, filename="pub_ok.core", base_dir=tmp_path), name="pub_ok")
    assert proc.returncode == 43

    bad_src = (
        "import api\n"
        "exit(api._secret(5))\n"
    )
    with pytest.raises(ModuleError, match="private"):
        compile_all_layers(bad_src, filename="pub_bad.core", base_dir=tmp_path)
