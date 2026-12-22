# Changelog

## Unreleased — Rounds 23–37 (Post-v0.8.0 Native Toolchain, REPL v2, ARM64 Backend, Zero-Heap Ergonomics & Core 4)

- **Round 37 — Core 4 ergonomics & homogeneous specialized lists:**
  - `std/dict.core`: added tombstone-safe iteration (`next_slot(d, prev)`, `slot_key(d, slot)`, `slot_val(d, slot)`).
  - `std/list.core`: added `remove_at`, `swap_remove`, `insert_at`, `reverse`, and in-place iterative Shell `sort` (zero recursion, zero heap).
  - New arena-backed specialized modules: `std/flist.core` (flat IEEE-754 `f64` list via `f64_bits`/`f64_from_bits`), `std/strlist.core` (contiguous flat byte buffer + `(off, len)` slots for `[]u8`), and `std/strbuf.core` (bounded explicit string builder with overflow flag, `cstr`, `eq_str`, `write_fd`).
  - `std/string.core`: imported `std.arena` and added `O(n)` cursors (`next_line_end`, `next_line` stripping trailing `\r`, `next_split_end`, `next_split`) plus `to_lower_into`, `to_upper_into`, `replace_into`.
  - `compiler/stratac.core` (0 new keywords): added lazy `unwrap_or(r, fallback)`, `unwrap_err(r)` (returns `Err` payload or `0`), `expect(r, "msg")` (writes clean `"PANIC: <msg>\n"` to stderr with no NUL byte and exits `101`; preserves `Ok` value), and `emit_slice_eq_ro` enabling `s == "lit"`, `s != "lit"`, and `"lit" == s` for `[]u8` slicevars/params.
  - Added `tests/std/test_{flist,strlist,strbuf}.core`, extended `test_{dict,list,string}.core`, updated `scripts/test.sh` group `[14/18]` (`66` files, `156/156` passed, `2` skipped, `0` untested std, `109/109` mutations) and added group **`[18/18]`**.
- **Rounds 32–36 — Zero-heap ergonomics, compiler/CLI primitives & `bin/` promotion (`d9bf636`, `95fe310`, `0d00821`):**
  - Added zero-heap `fmt(dst, cap, "...{expr}...")` builtin (bounded, null-terminated, supports `i64`, negative ints, expressions, `[]u8` slices, and `cap <= 0` → `0`) and multi-pattern `match` (`case 1 | 2 | 3`, `case "build" | "b"`, `case ""`, `else`) in `compiler/stratac.core`.
  - Added `win_open`, `win_resize`, `win_present`, and `win_close` lifecycle helpers to `std/wayland.core` (`_wl_st[41]`).
  - Added internal compiler helpers `emit_jmp()`, `emit_jcc(cc)`, and `ro_put_str(s)` in `compiler/stratac.core` (`-135` lines, removing 3 ASCII byte-dump blocks incl. 27-line `PANIC`), `j_begin(cmd, ok)` / `j_end()` in `tools/strata_common.core`, `_argv2.._argv5` in `tools/strata_cli.core`, and switched redundant 3-line `slice_ptr` wrappers in `tools/` to built-in `buf.ptr`.
  - Added `scripts/test.sh` group **`[17/17]`** (testing `fmt(...)`, multi-pattern int/str `match`, and `std.wayland` `win_*` type-check) and promoted all 8 verified binaries into `bin/` (`make promote RELEASE=1`).
- **Bootstrap reliability & diagnostics (Round 30, `43eac50`):**
  - Switched `Makefile` `bootstrap` writes to atomic `<bin>.tmp && mv -f` (eliminates `ETXTBSY` and 0-byte truncation when rebuilding active binaries) with `[ -s build/stratac ]` fallback to `bin/stratac`.
  - `compiler/stratac.core` now prints the actual negative Linux `errno` on `openat` output failure (`stratac: failed to open output file (errno=...)`) for both x86-64/PE64 and `--arm64`.
- **Native W^X REPL v2 & Experimental `linux-arm64` AAPCS64 backend v2 (Rounds 28–29, `268cb2c`, `629850b`):**
  - Upgraded `stratac --repl` to single-page 64 KB W^X JIT v2: `0x0010` built-in `rp_print_i64`, `0x00C0..0x7FFF` persistent user `fn`s (up to 64 fns, recursion, stack args, globals), `0x8000+` transient eval, `if/else if/else`, `loop [cond]`, `break`, `continue`, `return`, `print(expr)`, multi-line `{ ... }`, `_` last result, safe div-by-zero frame unwind inside `fn`, and `:fns` / `:disasm` / `:load <file>` / `:reset`.
  - Added experimental `--target linux-arm64` / `--arm64` (`EM_AARCH64=183`, 64 KB-aligned W^X `R-X` `.text` + `R--` `.rodata`, zero RWX): AAPCS64 functions (recursion, up to 8 params, 32 locals/scope), `if/else if/else`, `loop/break/continue`, `return`, `+ - * / % << >> & | ^ == != < <= > >= and or not += -= *=`, `print("...")`, `print(i64_expr)` (`UDIV`/`MSUB`), `exit(expr)`. Unsupported declarations (`table`, `struct`, `buf`, `import`, `enum`, `const`) fail honestly with `exit(2)`. Verified via independent Python A64 bit-field CPU simulator and ELF64/W^X header tests (no `qemu-aarch64` in CI/sandbox).
  - Promoted `bin/` from Round 9 (`35307b7`) to Round 28 (`268cb2c`, `790K`, upgrades seed `exit()` from `SYS_exit` to `SYS_exit_group`).
- **Modular CLI split & cleanup (Rounds 27–28, 31):**
  - Extracted `tools/strata_cov.core` (`629` lines) and `tools/strata_dev.core` (`787` lines) from `tools/strata_cli.core` (`5,255 -> ~3,980` lines), deleted dead `_pb_end` / `_write_file_simple` helpers and unused `saved_ti` in `compiler/stratac.core`, updated `--help` and `scripts/test.sh` `[1/16]..[16/16]` labels. All 10 `tools/*.core` modules pass `strata check --warn-unused` with `0` warnings.
- **Language & Stdlib (Rounds 23–26):**
  - `const [...]` `.rodata` byte arrays, `std.gfx` (headless XRGB8888 + `.rodata` 8×16 font + PPM), unified `std.file`, baseline-SSE2 `f64`, `std.net` (TCP/UDP/DNS/HTTP/poll), `std.dict` auto-rehash, `std.wayland` clipboard (`wl_data_device_manager`), `gui_test` keyword, `--warn-unused` flag, `parse_primary()` paren comparison fix, and `tests/std/test_dev.core` (`untested_std: 0`).
  - Verified suite totals: `16/16` zero-Python native test groups, `63/63` files, `151/151` tests (`2` skipped), `4448/6865 (64.7%)` lines, `1878/3340 (56.2%)` branches, `109/109 (100.0%)` mutations.

## Unreleased (Post-v0.8.0: Native Toolchain Batches 1–7, S0–S3 Syntax & Docs Sync)

- **Stage 2 optimizations & unified Log + Test + Debug:**
  - `compiler/stratac.core` (`180,844 B` fixed point, `-4.5 KB`): added **Additive Tail-Call Optimization** (`return <lhs> + <self>(<arg>)` loop rewrite) and **`parse_cmp` `imm8` fast-path** (`cmp rax, imm8`), cutting Stage 2 `fib(35)` wall time by ~29%.
  - Connected **`std.log`** automatically into **`strata test`** (Stage 0 + Stage 2: auto `log.test_begin()` / `log.test_end(passed)` per `test "..."` block with silent pass and JSONL auto-dump on failure, plus parsed `"logs"` array in `strata test --json`) and **`strata debug`** (`core2_interp` intercepts `std__log__*` + supports `SliceConst`, new `(strata-dbg)` `logs`/`log` command).
  - Fixed Stage 0 `guard` compound boolean negation (`and`/`or` via De Morgan's law in `parser.py`), reordered `.github/workflows/release.yml` to run `make bootstrap` before `pytest -q`, and moved `examples/benchmark_studio.core` & `examples/sdup.core` into `examples/`.
- **Zero-Python native toolchain (`7` binaries via `make bootstrap`):**
  - Added pure-STRATA `tools/strata_fetch.core` (`build/strata-fetch`, `47K`): `getdents64` + `lstat` recursive `*.core` hashing (skips `.git` and symlinks), byte-identical `compute_core_tree_sha256` & `strata.lock` JSON, `sha256` tamper verification, `git =` fallback sentinel (`rc=75`), **171.2× faster** (`105.77 ms -> 0.62 ms`).
  - Added pure-STRATA `tools/strata_mutate.core` (`build/strata-mutate`, `43K`): zero-libc mutation tester with `WNOHANG` + 5 ms `nanosleep` + `SIGKILL` 2 s timeout (**5.1× faster**, `114.23 ms -> 22.48 ms`).
  - Upgraded **`std/log.core`** to production v2: JSONL default (`0=json`, `1=text`, `2=syslog` `<PRI>` + JSONL for `systemd-journald`), 8-byte word payload copy, full JSON control-char escaping, independent `--log-level` (sink) vs `--log-cmd` (stderr) thresholds, compile-time build flags in `stratac`/`strata build` (`--log-path=stderr|fd:N|unix:/dev/log|*.ring|*.log`, `--log-level=`, `--log-cmd=`, `--log-size=`, `--log-format=`, 0 B emitted without `import std.log`), `std/sys.core` `ftruncate`/`socket`/`sendto`, and zero-Python **`strata log tail [--text] [--last=N] [--once] <file.ring>`**.
  - Added Core 4 hardware-friendly ergonomics (Stage 0 + Stage 2, 0 B overhead in Core 0–2): `=>` token, **`guard cond else { ... }`** (early-exit desugar to negated `if`), and **`when { cond => expr, ..., else => expr }`** (expression desugar to `IfExpr`, requires `else =>`).
  - Added zero-libc, zero-heap stdlib modules: **`std/log.core`** (thread-safe `128 × 128 B` Flight Recorder ring buffer, text/JSON output, `test_begin()`/`test_end(passed)` auto-dump on failure), **`std/codec.core`** (LE/BE 16/32/64, hex, RFC 4648 Base64, RFC 3629 UTF-8 validator), **`std/io.core`** (caller-buffered `BufWriter`/`BufReader` + `read_line` + `INT64_MIN` `write_i64`), **`std/channel.core`** (bounded MPMC ring buffer on `std.sync`), plus **`Condvar`** and cyclic **`Barrier`** in **`std/sync.core`**.
  - Fixed CI (`tests/unit/test_stdlib_cpuid_and_peephole.py` missing `import pytest`, `.github/workflows/ci.yml` runs `make bootstrap` before `pytest -v`, `.github/workflows/release.yml` ships all 7 binaries).
  - Added zero-libc stdlib libraries: **`std/sync.core`** (`Mutex`, `Once`, `WaitGroup`, `RwLock`, `Semaphore` on `std.atomic` + Linux `futex(2)`), **`std/fs.core`** (`stat_mode`, `exists`, `is_dir`, `is_reg`, `is_symlink`, `file_size`, `mkdir_p`, iterative symlink-safe `rm_rf`), **`std/toml.core`**, **`std/json_scan.core`**; expanded **`std/sys.core`** (+8 syscalls incl. `futex` w/ `r10 = rcx`, `lstat`, `getdents64`, `getcwd`, `nanosleep`, `kill`, `rename`, `rmdir`) and **`tools/strata_common.core`** (`puts`, `cstr_*`, `wait_rc`, `j_hex_u64`, `j_cstr_basename`, `j_buf_span`).
  - Slimmed `tools/strata_cli.core` (`1,773` lines; `clean` now uses `fs.rm_rf` with zero `/bin/rm` dependency even under `PATH=/nonexistent`), `tools/strata_fetch.core` (`650` lines), and `tools/strata_mutate.core` (`815` lines).
  - Updated `tools/strata_cli.core` (`build/strata`): native-first launcher for `build`, `run`, `test`, `mutate`, `fetch`, `bench [--json]`, `check` (text), `xray` (text), and `verify` (text); zero-Python `--version`, `features` (**398.5× faster**), `repl`, `exec`, `inspect [--json]`, `doc`, `new`, `clean [--json]`, `sign [--json]`, `verify-sig [--json]`, and `--native` `check --json`/`verify --json` (**88.7× faster**). Added `_spawn_capture_all` so `verify-sig` text mode emits clean stderr without raw JSON.
  - Promoted `std/sha256.core`, added runtime CPUID AVX2 dispatch + scalar fallback + Core 1 peepholes (`CmpImm`, `CmpReg`/`AddReg`), and fixed `std/sys.core` `wait4` Linux `x86_64` ABI (`r10 = rcx` + `r10` clobber).
- **Stage 2 parity & bugfixes:**
  - `compiler/stratac.core` (`173,230 B` fixed point): module-scoped `mod_id` dispatch, `[]u8` fat returns (`std.string.trim`/`trim_left`/`trim_right`/`split_nth` parity), `file_write` on `[]u8` variables, checked `file_read_to` error handling (`-1` on error), standalone `__atomic_*`/`__sys_*` statements, accurate `INT64_MIN` printing, and multi-flag CLI loop.
  - Added `gcc -O3 -march=native` and `rustc -C opt-level=3 -C target-cpu=native` to `benchmarks/run_benchmarks.py` and `suite/run_suite.py`; updated `README.md` with symmetric benchmarks, honest SUEF v1 & STRATA Shield descriptions, Stage 0 vs Stage 2 parity table, and concise opening snippet.
- **Core 4 syntax parity (Stage 0 + Stage 2, 0 B Core 0–2 overhead):**
  - Named global scalars `var name: i64 [= init]` and grouped `var a, b, c: i64 [= init]` (hex/negative initializers, `+=`/`-=`/`*=`, `{name}` print interpolation); fixed Stage 0 multi-`var` initializer loop indentation so every variable in `var x, y: i64 = 7` is initialized.
  - Bare `return`, parenthesized boolean conditions `(a and b) or c` in `if`/`loop`, single-expression functions `fn f(...) [-> T] = expr`, and static 1-column table initializers `table T[N] = [c0, c1, ...]` (preserved across imported modules and `strata test`).
- **Compiler & stdlib cleanup:**
  - `compiler/stratac.core`: `emit_hex`/`emit_hu32`, `eat`/`adv`, `tok_is(s, l, "kw")` (replacing 19 ASCII-byte helpers), removed `table st[56]` (`999 → 0` magic `st.v[idx]` refs), and **diamond-import deduplication** in `parse_import_stmt()`.
  - Added `std/sys.core` (Linux x86-64 zero-libc `core1` syscall wrappers), `tools/strata_common.core`, and `tools/strata_sha256.core` (using `table _sha_k[64] = [...]`). Removed 38 duplicated `core1 fn _sys_*`/`_slice_ptr` definitions across `tools/*.core`.
- **Docs & tutorial sync:** updated `README.md`, `docs/TUTORIAL.md` (added Section 23 and removed stale `std.string` Stage 2 limitation note), `skills/strata/SKILL.md`, and `CHANGELOG.md`.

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
- **Native Launcher, Docs Tool, Stage 2 `--protect` & CI/Release (`k1` `05280d7`, `k2` `16cef7e`, `k3`):**
  - `src/strata/cli.py` trimmed (`1,220` → `1,029` lines) with expanded `tools/strata_exec.core` delegation (`k1`).
  - **`tools/strata_cli.core` (`build/strata`) + POSIX `./strata` wrapper:** zero-Python native dispatcher covering `--version`/`-v` (`33,726 B` in `k3`), `repl`, `exec`, `inspect --json`, `sign --json`, `verify-sig --json`, `doc`, `new`, `clean`, and `--native` (`STRATA_NATIVE=1`) `build` / `run` / `test` with seamless fallback to `python3 -m strata.cli` (`STRATA_PYTHON=1` forces Stage 0).
  - **`tools/strata_doc.core` (`build/strata-doc`):** pure-STRATA `@no_alloc` documentation extractor producing byte-identical Markdown to `src/strata/frontend/docs.py`.
  - **Stage 2 `--protect` (STRATA Shield v1, strict W^X):** deterministic per-string FNV-1a/XOR encoding in `.rodata` with stack decode across Linux ELF64 and Windows PE32+ (including `print("{x}")` segments), multi-flag CLI loop (`-g`, `--test`, `--xray`, `--windows`, `--json`, `--protect`, `--target <tgt>`), and `stratac --repl` input buffer raised from `1,000` → **`8,192` bytes**.
  - **SIMD clobber validation (`src/strata/ir/`):** `SIMD_REGISTERS` (`xmm0..xmm15`, `ymm0..ymm15`) accepted in `clobbers(...)`, `validate_clobbers` coverage for 7 XMM/YMM instructions, and `MovToXmm` register range check (`0..15`).
  - **CI & Release (`make bootstrap` = 5 binaries):** `.github/workflows/release.yml` builds and publishes all 5 native Linux binaries (`strata`, `stratac`, `strata-exec`, `strata-pack`, `strata-doc`) plus tarball & `SHA256SUMS.txt`; `.github/workflows/ci.yml` adds zero-Python bootstrap smoke tests and real `windows-latest` execution checks for both Stage 0 and Stage 2 `--target windows-x86_64 --protect` PE32+ binaries.
