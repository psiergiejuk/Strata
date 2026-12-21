# Changelog

## v0.8.0 — 2026-12-21

### Highlights (M1–M4 + Hardening + Zero-Python Native Paths)

- **M1 — Stage 2 Parity & Modulo (`cd287a7`, `acab04f`, `343224d`):**
  - `15/15` `suite/` parity (`run` and `--test`) in pure-STRATA `compiler/stratac.core`.
  - `@target(linux|windows)`, `pub fn`, Linux `extern` skipping, `Option<T>` / `match` / `tbl.min`/`tbl.max`, standalone `?`, CWD-independent imports, transitive `with mock` isolation.
  - Integer `%` modulo operator across Stage 0 and Stage 2 (C/x86 `idiv` semantics; constant `% 0` and `f64` rejected).
- **M2 — Core 4 Ergonomics (`a8944de`):**
  - Arbitrary `{expr}` interpolation inside `print(...)` (preserving JSON braces and unknown literals).
  - `if ... { ... } else { ... }` expressions (including `else if` chains and nesting, short-circuiting).
  - Implicit `exit(0)` and `strata run` parity (0 B Core 0–2 cost).
- **M3 — Opt-In Arena Stdlib (`92711bc`):**
  - `std.arena`, `std.list`, `std.dict`, plus `std.file` (`can_read`, `write_text`, `append_text`, `write_exec`) and `std.string` (`eq`, `index_of`, `trim_left`, `trim_right`, `count_parts`, `split_nth`) — 0 B overhead when unused.
  - Fixed `KeyError: 'fd'` for `file_write(fd, str)` in `core2_to_core1.py` and `no_newline: True` handling in `core3_to_core2.py`.
- **M4 — Native W^X In-Memory REPL (`47c5f58`):**
  - Atomic strict W^X primitive `__sys_wx_exec(code_ptr, size, arg0) -> i64` (`mprotect(RX) -> call r12 -> mprotect(RW)`, page-alignment checks, never `RWX`, `-1` on Windows/invalid args).
  - Native `stratac --repl` and `strata repl` (zero `libc`, zero VM, 511 named vars, `=`, `+=`, `-=`, `*=`, `+ - * / %`, bitwise/shifts, comparisons, short-circuit `and`/`or`, `not`, `if/else`, `:vars`, `:reset`, `:help`, `exit`).
- **Docs, Examples & `strata features` (`bf5806a`):**
  - Updated `README.md`, `AGENTS.md`, `skills/strata/SKILL.md`, `docs/TUTORIAL.md`, `docs/ROADMAP.md`, `docs/CORE2_CONTRACT.md`, and `strata features` manifest.
  - Added `examples/ergonomics_demo.core` and `examples/wx_exec_demo.core`.
- **Security Hardening & Zero-Python Tooling (`23351d6` + `v0.8.0`):**
  - `pe64.py`: case-insensitive DLL merging, `.iat.{fn_name}` collision protection, and 64-bit ASLR flags (`DllCharacteristics = 0x0160`: `NX_COMPAT | DYNAMIC_BASE | HIGH_ENTROPY_VA`; all relocs are RIP-relative).
  - `--protect`: replaced hardcoded `0x5A` XOR key with deterministic per-string SHA-256 keys.
  - `compiler/stratac.core`:
    - Standalone `__atomic_*` and `__sys_*` call statements.
    - `INT64_MIN / -1` and `INT64_MIN % -1` traps in `stratac --repl` + unsigned `div` fix in `emit_print_i64_nl()` for accurate `INT64_MIN` output.
    - **`[]u8` fat returns `(rax, rdx)` from functions** (full Stage 2 parity for `std.string.trim`, `trim_left`, `trim_right`, `split_nth`).
    - **Module-scoped `mod_id` function dispatch** (eliminates flat `fns` table collisions across imported modules).
  - `tools/strata_pack.core`: strict JSON `.sig` validator (rejects malformed JSON, duplicate keys, unknown fields, trailing data, mismatched `algorithm`/`size`, constant-time `sha256`/`hmac`).
  - `Makefile` (`make bootstrap`, `make repl`) & `src/strata/cli.py`: native delegation for `strata repl` (SHA-256 cached `stratac`), `strata exec` (`strata-exec`), `strata sign --json` & `strata verify-sig --json` (`strata-pack`), and new `strata build --native`.
