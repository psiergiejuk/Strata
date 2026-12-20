from __future__ import annotations

from strata.backend.elf64 import emit_from_core0
from strata.pipeline import compile_all_layers


def test_std_string_and_path_modules(run_elf):
    src = (
        "import std.string\n"
        "import std.path\n"
        'raw = "  /usr/local/bin/strata.core  "\n'
        "clean = string.trim(raw)\n"
        "base = path.basename(clean)\n"
        "dirp = path.dirname(clean)\n"
        "ex = path.ext(clean)\n"
        "score = 0\n"
        "if path.is_abs(clean) == 1 { score += 1 }\n"
        'if path.has_ext(clean, ".core") == 1 { score += 2 }\n'
        'if string.starts_with(clean, "/usr") == 1 { score += 4 }\n'
        'if string.ends_with(base, ".core") == 1 { score += 8 }\n'
        'if string.contains(clean, "local/bin") == 1 { score += 16 }\n'
        'if string.parse_i64("-42") == -42 { score += 32 }\n'
        "if base.len == 11 and dirp.len == 14 and ex.len == 5 { score += 64 }\n"
        "exit(score)\n"
    )
    layers = compile_all_layers(src, filename="std_str_path.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="std_str_path")
    # 1 + 2 + 4 + 8 + 16 + 32 + 64 = 127
    assert proc.returncode == 127


def test_std_collections_module(run_elf):
    src = (
        "import std.collections\n"
        "score = 0\n"
        "if collections.next_pow2(17) == 32 { score += 1 }\n"
        "if collections.ring_next(7, 8) == 0 and collections.ring_prev(0, 8) == 7 { score += 2 }\n"
        "bits = 0\n"
        "bits = collections.bitset_set(bits, 3)\n"
        "bits = collections.bitset_set(bits, 10)\n"
        "bits = collections.bitset_set(bits, 42)\n"
        "if collections.popcount64(bits) == 3 { score += 4 }\n"
        "bits = collections.bitset_clear(bits, 10)\n"
        "if collections.bitset_test(bits, 10) == 0 and collections.bitset_test(bits, 42) == 1 { score += 8 }\n"
        'h1 = collections.hash_bytes("strata")\n'
        'h2 = collections.hash_bytes("strata")\n'
        'h3 = collections.hash_bytes("other")\n'
        "if h1 == h2 and h1 != h3 { score += 16 }\n"
        "exit(score)\n"
    )
    layers = compile_all_layers(src, filename="std_coll.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="std_coll")
    assert proc.returncode == 31


def test_std_crypto_and_process_modules(run_elf):
    src = (
        "import std.crypto\n"
        "import std.process\n"
        "score = 0\n"
        'if crypto.const_time_eq("secret-token", "secret-token") == 1 { score += 1 }\n'
        'if crypto.const_time_eq("secret-token", "secret-tokeN") == 0 { score += 2 }\n'
        'if crypto.fnv1a_64("abc") != crypto.fnv1a_64("abd") { score += 4 }\n'
        'if crypto.djb2("strata") == crypto.djb2("strata") { score += 8 }\n'
        'if crypto.xor_checksum("AA") == 0 { score += 16 }\n'
        "r1 = crypto.random_i64()\n"
        "r2 = crypto.random_i64()\n"
        "if r1 != r2 { score += 32 }\n"
        "if process.pid() > 0 and process.ppid() > 0 and process.uid() >= 0 and process.gid() >= 0 { score += 64 }\n"
        "exit(score)\n"
    )
    layers = compile_all_layers(src, filename="std_crypto_proc.core")
    proc = run_elf(emit_from_core0(layers["core0"]), name="std_crypto_proc")
    # 1 + 2 + 4 + 8 + 16 + 32 + 64 = 127
    assert proc.returncode == 127
