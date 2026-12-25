# Changelog

## Windows PE32+: working `TensorF32`, no Linux syscalls, real ASLR (`round 9`)

- **`std.tensor` f32 returned zeros on `windows-x86_64`.** `__f32_get_at` and `__f32_set_at`
  (`compiler/src/35_simd_kernels.core`) were VEX/AVX-encoded, so they had a `g_win64` stub that emitted
  `xor eax, eax` — every read gave `0.0` and every write was a no-op. That was the *only* thing the
  documented scalar fallback touches (`_ld32`/`_st32` → `_to32`/`_to64`, `_gemm_f32_exec`, `_ewise_f32`,
  `tensor_nn.get_f32/set_f32/layernorm_f32/gelu_f32/softmax_f32`), so the whole f32 half of the library was
  dead on Windows while `WIN_TENSOR_OK` still printed — the CI smoke test never compared a number.
  Both accessors are now **baseline SSE2** (`cvtss2sd xmm0, [rdi+rsi*4]` / `movq xmm0, rdx; cvtsd2ss;
  movss [rdi+rsi*4], xmm0`) with **no** per-target stub, which also drops the undocumented AVX requirement
  on old x86-64 Linux CPUs. The smoke test in `ci.yml` now asserts values (`get_f32(cf,0) == 4`,
  `set_f32`+`get_f32` roundtrip, GELU > 0, LayerNorm == 0, …) and fails the Windows job on exit code.
- **A second, unreported wrong-answer bug in the parallel GEMM path.** `gemm_raw`/`matmul_f32` split rows
  between a worker thread and the main thread, but `thread_spawn` returns `0` on Windows — the code then ran
  only `j0` and returned, leaving rows `[mid, m)` of `C` **uncomputed** for `m >= 16 && m*n*k >= 8e6`.
  Both modules now check the handle and run both tiles inline when no worker started.
- **No Linux `syscall` (`0F 05`) inside PE32+ any more.** The f64 printer (5 sites), the `[]u8` printer
  (3 sites) and `expect(...)` hard-coded `mov rax, 1; mov rdi, 1; 0F 05`; on Windows `rax = 1` is not
  `write`, so `print("f={f}")` produced nothing and `expect` fell through into the failing code
  (`exit(60)` is not a Windows syscall either). They share one target-aware `emit_write_rsi_rdx()`
  (`GetStdHandle(-11)` + `WriteFile` on PE32+, `write(1, …)` on ELF64), and `expect` has a
  `WriteFile` + `ExitProcess(101)` path (`emit_win_expect_panic`). Verified: a `-g` PE of
  `print("f={f}")`/`print(slice)`/`expect(r,"msg")` contains **0** `0F 05` bytes (was 5/2/2), while the
  Linux builds are byte-for-byte unchanged and still print `f=3.250000` / `PANIC: boom` + exit `101`.
- **Honest rejects instead of silently wrong Windows binaries.** `file_open`/`file_read`/`file_read_to`/
  `file_write`/`file_write_buf`/`file_close` and `time`/`sleep_ms` (`__sys_time`, `__sys_monotonic_ns`,
  `__sys_sleep_ms`) have no PE32+ lowering, so they now fail the build with
  `error: windows-x86_64: file_open is not implemented on this target (it would emit a Linux syscall); use linux-x86_64`
  instead of emitting a Linux syscall. Everything that *does* have a lowering stays: `__sys_shm_alloc`
  (`VirtualAlloc`), `__sys_shm_free` (no-op), `__sys_wx_exec` (`-1`), `thread_spawn`/`thread_join` (`0`).
  [docs/COMPATIBILITY.md §1.2](docs/COMPATIBILITY.md) tabulates the whole Windows surface.
- **ASLR is actually on.** `build_pe64()` wrote `DllCharacteristics = 0x0100` (NX_COMPAT only) while the
  CHANGELOG had been claiming `0x0160`; it now writes `NX_COMPAT | DYNAMIC_BASE | HIGH_ENTROPY_VA` **and**
  emits a 12-byte `.reloc` section (one `IMAGE_REL_BASED_ABSOLUTE` block) plus the base-relocation data
  directory entry — without that directory the loader ignores `DYNAMIC_BASE`, so the flag alone would have
  been cosmetic. All references stay RIP-relative, so no real fixups are needed. `scripts/test.sh` pins
  4 sections (`5` with `--icon`), `DllCharacteristics == 0x0160` and the `.reloc` header.
- **Budget:** `stratac` 610 → 612 KB (G7) for the shared write helper, the Windows `expect` path, the
  `win_unsupported()` rejects and the PE `.reloc` section (+1.2 KB total); `30_symbols_expr.core` stays at
  the G5 ratchet (2850 lines) by folding the per-builtin guards into `win_reject_syscall_builtin()`.

## Honest ARM64, a real Windows panic, fence-free containers (`round 8`)
## Honest ARM64, a real Windows panic, fence-free containers

- **`linux-arm64` is now explicitly experimental and refuses what it cannot lower.** The AArch64 back-end is a
  second, still-incomplete front-end (~2.6 kLOC vs ~7.4 kLOC for x86-64), and one construct escaped the
  "no silent drops" rule: `?` compiled to **nothing**, so a function with `?` and its `?`-free twin produced
  **byte-identical** ELF64 binaries (a wrong answer with exit code 0). `compile_arm64_and_write()` now calls
  `a64_reject_unsupported()` (scans for the `?` token, `a64_fail` -> exit `2`) and prints, on every ARM64 build,
  `warning: linux-arm64 is EXPERIMENTAL: unsupported constructs are rejected, not lowered silently`.
  What the subset refuses (all hard errors, exit `2`) is now documented in
  [docs/COMPATIBILITY.md §1.1](docs/COMPATIBILITY.md): `?`, `[]u8` element/`.len`, `match` alternation,
  `table`/`struct`/`enum`/`const`/`buf`/`import`, unknown calls. The `?`-free twin still compiles (test-pinned in
  `scripts/test.sh` group 15), so the reject is targeted rather than a blanket break.
- **Windows bounds-check panic no longer emits a Linux `syscall`.** `emit_bounds_check` and
  `emit_bounds_check_slot` inlined the panic path with a raw `0F 05` (`syscall`), which inside a PE is
  `STATUS_ILLEGAL_INSTRUCTION` instead of a panic — a `-g` Windows build of an out-of-bounds program contained
  **2** such instructions. Both paths now share one target-aware `emit_panic_oob()`: `ExitProcess(101)` on
  `--target windows-x86_64`, `write(2, ...)` + `exit(101)` on Linux. Verified: the PE has **0** `0F 05` (was 2),
  the Linux ELF still keeps its 7 and still prints `PANIC: index out of bounds` with `exit=101`.
- **Containers lost their fences.** `list` (59 sites), `dict` (87), `strbuf` (45), `strlist` (33) and `flist` (31)
  now touch elements with `arena.ld64`/`arena.st64` instead of the `mfence`-carrying `arena.rd64`/`arena.wr64`.
  On 200 k elements: `list.push` **27.0 -> 4.1 ms (x6.6)**, `strbuf.push_byte` **20.1 -> 2.9 ms (x6.9)**,
  `dict.put` **18.1 -> 7.3 ms (x2.5)**, `list.get` **14.8 -> 6.5 ms (x2.3)**. This matches the memory model the
  compiler already enforces (an unsynchronised `Arena` handle cannot be passed to `thread_spawn`); the fenced
  helpers stay public for hand-written shared state.
- **`std.jpeg` and `std.gfx` can finally give their `mmap`s back.** `jpeg.decode_rgba_jpeg` hands out a raw
  `mmap`ed RGBA buffer with no counterpart, so a decode loop leaked address space forever; new
  `jpeg.free_rgba(ptr, w, h)` unmaps `page_align(w*h*4)` (`-1` for a null/zero argument). `gfx.init` reserves up
  to 33 MB for the canvas with no teardown; new `gfx.shutdown()` munmaps it, resets the module and is
  idempotent, so `init` can follow again. Both documented under *Ownership* in
  [docs/STDLIB_REFERENCE.md](docs/STDLIB_REFERENCE.md) and covered by `tests/std/test_gfx.core`.
- **Release workflow ships every binary.** `.github/workflows/release.yml` packaged 9 of the 14 binaries
  `make bootstrap` builds — `strata-c67`, `strata-core-level`, `strata-lsp`, `strata-mcp` and `strata-repl`
  never reached a release. The copy loop, tarball members, `SHA256SUMS` and release assets now list all 14, and a
  new golden rule (**G9**, gate 9/9) fails the build when a built binary is missing from the packaging loop or from
  the published asset list (verified by sabotage). The ARM64 `?` and Windows `0F 05` regressions are pinned by new
  cases in `scripts/test.sh`.
- **Docs no longer promise contracts the compiler does not check.** `@must_close` and the effect attributes
  (`@pure`, `@no_alloc`, `@no_io`, `@no_syscall`) are **accepted and then ignored** — `strata check` reports an
  `@no_alloc` function that allocates a `buf`, an `@no_io` function that calls `print` and a `@pure` function that
  writes a global all as `OK`; only `@no_recurse` is verified. There is no `E2002` must-close diagnostic (`E2002`
  is *"undefined function"*). [LANGUAGE_REFERENCE.md §8](docs/LANGUAGE_REFERENCE.md),
  [ARCHITECTURE.md](docs/ARCHITECTURE.md), [ROADMAP.md](docs/ROADMAP.md) and the README now say so, ROADMAP's two
  `[x]` promises became `[~]`, and the gap is listed as open work.

## Core 0–7 Levels, `strata-core-level`, Stdlib 61 & `0.9.0` LSP (`fbdc4cb`)

- **Core 0–7 strict onion enforcer (`docs/CORE_LEVELS.md`, `docs/CORE_LEVELS_REVIEW.md`):**
  - Added modular zero-`libc` `build/strata-core-level` (`87 KB`, split across `tools/strata_core_level.core`, `strata_core_level_patterns.core`, and `strata_core_level_rules.core` with `23` `@mutate(100)` rules mirrored 1:1 in `tests/core_levels_mutate.core`).
  - Integrated `core-level` into `tools/strata_cli.core` (`32` commands in `strata features`), live `source: "strata-core-level"` diagnostics (`E6000`–`E6010`/`E6900`) into `tools/strata_lsp.core`, `make test-core-levels` into `.github/workflows/ci.yml`, and `strata-core-level` into `make bootstrap` + Golden Rule G2 (`12` binaries).
  - Added `43` runnable examples (`examples/levels/core0..core7_*.core`: `2` each for `Core 0–1`, `6` each for `Core 2–4`, `7` each for `Core 5–7`), 6-layer `examples/levels/onion_app/` (`Core 7 → 6 → 5 → 4 → 3 → 2`, `36, deinits=2`), `tests/test_core_levels.sh` (`287` assertions, `64/64` matrix, `20/20` meta-mutants), and `tests/tools/test_core_level_patterns.core` (`@mutate(100)`).
- **Compiler, Stdlib & `exp/core67/` updates:**
  - `std/arena.core`: added non-atomic Core 6 `@no_alloc fn alloc_local(a: Arena, size: i64) -> i64` (zero `mfence`); covered by unit & `@mutate(100)` tests in `tests/std/test_arena.core`.
  - `compiler/src/40_stmt_fn.core`: extended `parse_core1_fn` with `+=` (`rax += rdi|rsi|rdx|rcx`).
  - `std/` (`a0fbfb0` `1-stl`/`2-std`/`3-std` + `fbdc4cb`): split `std.tensor` → `tensor_core`/`tensor_nn` and `std.ui` → `ui_render` (**`61`** `std.*` modules, `28,917` L); converted `for ... in` loops in `std/math.core`, `std/crypto.core`, `std/tensor_core.core`, `std/tensor_nn.core` and added `@core(4)` to `std/tensor.core` so **`61/61 std/*.core`** pass `strata core-level --check-imports` with zero `E6010`/`E6900`.
  - `exp/core67/`: added 48-bit ptr + 16-bit ABA generation tag on `free_head` (`arc_alloc`, `arc_release`, `pool_pop_slot`, `pool_push_slot`), `sso_hash_full` (full 16 bytes alongside `sso_hash_two_words`), and fixed `opt_w4_cow.core`; `13/13` programs compile and exit `0`.
  - Test suite totals: **`94` files, `255/255` tests passed (`3` skipped), `82.7%` lines / `65.9%` branches, `306/320` mutants (`95.6%`, `34` configured files), `0` untested `std.*`**.

## Unreleased — Rounds 23–54 (Post-v0.8.0 Native Toolchain, REPL v2, ARM64 Backend, Core 4/5, Nominal Handles, Security Policy/Fuzz, Tensor/Autograd, Vulkan SPIR-V & `.spkg` Package Manager)

- **Round 54 — `.spkg` package manager hardening, core features & docs:**
  - `std/spkg.core`: full **SemVer 2.0.0** prerelease/`+build` ordering in `cmp_semver`, `valid_ver_req` (rejecting leading/duplicate/trailing commas), `match_semver` (`""`/`*`/`"latest"`, `=`, `^`, `~`, `>=`, `<=`, `>`, `<`, space/comma AND conjunctions, prerelease opt-in, upper-bound prerelease rejection), and packing of `LICENSE.md` / `CHANGELOG.md`.
  - `std/json_scan.core`: fixed `find_key` to require `:` after optional ASCII whitespace so string values matching a key name (e.g. `"source": "path"`) never shadow subsequent keys.
  - `tools/strata_pkg.core`: PID-scoped `.tmp.<pid>` temp files for downloads, index fetches, and atomic rewrites; streaming `index.json` and `strata.lock` writes (bypassing the 16 KB shared JSON buffer); RFC 2104 **HMAC-SHA256** detached `<out>.sig` signing/verification (`--key-file` / `STRATA_INDEX_KEY_FILE`, constant-time compare); BFS **transitive dependency resolution** (depth `<= 8`, max `64` deps) with cycle & version/source conflict checks; `strata update [pkg]`, `strata list` / `tree`, `strata cache [path|list|clean]`; `strata add` SemVer range + optional registry verification (`--no-verify`); and `strata remove` streaming atomic `strata.lock` pruning.
  - `tools/strata_cli.core`: raised `t_deps` `16 -> 64` and `_t_dep_buf` `8 KB -> 32 KB`, forwarded transitive dependencies from `strata.lock` and `.strata/deps/` as `--dep` flags, and dispatched `update`/`list`/`tree`/`cache` (`31` CLI commands, `40` `std.*` modules).
  - Docs & CI: added `docs/PACKAGES.md` (`.spkg` format, `index.json`, Alwaysdata deployment guide, SemVer ranges, HMAC signing, cache/transport/security, static limits & roadmap) and synced `README.md`, `AGENTS.md`, `skills/strata/SKILL.md`, `docs/ROADMAP.md`, and `.github/workflows/ci.yml` (`9-binary` toolchain).
  - Tests: expanded `tests/std/test_spkg.core` (`+2` unit tests for SemVer 2.0.0 ranges and `LICENSE.md`/`CHANGELOG.md` packing) and `scripts/test.sh` (`[14/22]` `73/177/180/43`, `[27/27]` R54 E2E checks).
- **Round 53 — Native `.spkg` package manager & Alwaysdata-ready static registry (`6031962`, `ca3d717`):**
  - Added `std/spkg.core` (streaming `@no_alloc` `"STRSPKG\x01"` archives, SHA-256 trailer, traversal protection) and `tools/strata_pkg.core` (`pkg pack|unpack|inspect|index`, `search`, `add`, `remove`, `sync` with `--frozen`/`--offline`, `file://`/`http://`/`https://` transport, deterministic `strata.lock` v2.0); added 9th binary `strata-pkg`.
- **Round 52 — Pure-STRATA SPIR-V 1.3 & Opt-In Vulkan Compute:**
  - Added `std/spirv.core` (pure-STRATA SPIR-V 1.3 binary emitter for 7 `f32` elementwise kernels + 16×16 shared-memory tiled GEMM) and `std/vulkan.core` (in-process Vulkan compute runtime with graceful static fallback).
  - Added opt-in `--vulkan` / `--link-dl` ELF64 dynamic linking in `compiler/src/50_emitters.core` & `tools/strata_cli.core` while keeping default builds 100% static and `PT_INTERP`-free.
  - Added `tests/std/test_vulkan.core`, `examples/vulkan_bench.core` (CPU AVX2+FMA vs Vulkan GPU benchmark, verified live on Intel UHD Graphics 620 / Mesa ANV), `scripts/test.sh` group **`[26/26]`** (incl. `/lib64` & `/usr/lib64` ICD detection), and synced `std.spirv` + `std.vulkan` in `strata features` (`39` stdlib modules).
- **Round 51 — 3-Tier `f32` AVX2+FMA Microkernels, Nominal Tensor Handles & SIMD Split:**
  - Extracted SIMD/tensor microkernels out of `compiler/src/30_symbols_expr.core` (`-1,005` lines) into `compiler/src/35_simd_kernels.core` (`10` compiler source files).
  - Added AVX2+FMA `f32` kernels (`dot`, `ewise`, `gemm`, `layernorm`, `softmax`, `gelu`), boosting `GEMM f32 512×512` (2T) on non-AVX-512 CPUs from `0.15` to **`83.01 GFLOP/s`** (`~553×`) and `MLP f32` 500-step autograd from `2.2 s` to **`28.3 ms`** (`~78×`).
  - Adopted nominal handle types (`Tensor`, `TensorF32`, `TensorBF16`, `TensorFP16`) across `std/tensor.core` (compile-time rejection of `f64`/`f32` mixing) and added `std.tensor` to `strata features`.
- **Rounds 48–50 — `std.tensor` (`f64`/`f32`/`bf16`/`fp16`, Autograd, Checkpoints, Conv2D & Transformer) (`c1b2b6c`, `2fcf03f`, `7d77b4f`):**
  - Added `std/tensor.core`, `tests/std/test_tensor.core`, and `examples/tensor_bench.core`: arena-backed 32 B/64 B-aligned storage, AVX2+FMA & AVX-512 microkernels with scalar fallback, 2-thread row-split GEMM, reverse-mode tape autograd (`backward`, SGD, Adam), `.stw` binary checkpoints with FNV-1a tamper detection, `Conv2D` (NCHW im2col + GEMM), `LayerNorm`, `Dropout`, `GELU`, `Causal Softmax`, `Multi-Head Attention`, and Pre-LN `Transformer` block.
- **Rounds 46–47 — Static Stack Budget, Seccomp, Fuzzing & Policy Engine (`6e6f747`, `5e98dff`):**
  - Added `@no_recurse`, `--stack-budget`, syscall/capability map + `STRACAP` binary trailer, `--emit-seccomp`, `strata fuzz`, `-g` slice bounds checks, bare `loop { ... }`, `fmt` sub-slices, and `strata verify` policy enforcement (`--max-stack`, `--allow-caps`, `--require-seccomp`) across ELF64 and SUEF bundles (`scripts/test.sh` groups `[23/26]`–`[24/26]`).
- **Round 45 — Ergonomics & zero-cost safety (`f3f57d0`):**
  - Added zero-cost module-scoped nominal handle types (`type Name = i64`) in `compiler/src/` and adopted them across `std/{arena,list,flist,strlist,strbuf,dict}.core` (`Arena`, `List`, `FList`, `StrList`, `StrBuf`, `Dict`); statically checked at calls, returns, assignments, `scope`, and `for ... in` (`0` literal remains valid).
  - Added debug-mode (`-g`) `0xDD` arena payload poisoning on `scope` exit (including `break`, 0 B overhead under `--release`) and compile-time warnings when a scope-backed `[]u8` slice escapes via `return` or outer variable assignment.
  - Upgraded `print("{expr}")` and `fmt(...)` interpolation to support `f64`, `[]u8` returns, calls with string literals, comparisons, and bitwise operators (preserving JSON braces `{"k":1}`), and added single-line `struct` parsing.
  - Added `scripts/test.sh` group **`[22/22]`** and synced `strata features`, `AGENTS.md`, `skills/strata/SKILL.md`, and `docs/CORE4_CORE5.md`.
- **Round 43 — Docs & agent skill sync:**
  - Synced `skills/strata/SKILL.md` with live `0.8.0` capabilities (`22` commands, `36` `std.*` modules, Core 4/5 collections/`for ... in`/`scope`/UFCS/top-level `?`, `fmt`, multi-pattern `match`, experimental `linux-arm64`, syntax traps; removed obsolete `for x in collection` prohibition).
  - Fixed both broken `../compiler/stratac.core` links, `~86 KB` size, and `build/stratac_all.core` instructions in `docs/TUTORIAL.md`, and added Section 24 linking `docs/CORE4_CORE5.md`.
  - Updated `docs/ROADMAP.md` (`v0.7` completed, `v0.8` current, `for x in collection` checked, `compiler/src/*.core`), `README.md` (`bin/` sizes `890K`, `22` commands, R42 `2216a0a`, `compiler/src/*.core`), `AGENTS.md`, and `docs/CORE4_CORE5.md`.
- **Round 42 — Compiler monolith split & deduplication cleanup (`2216a0a`):**
  - Split `compiler/stratac.core` (`10,536` lines) losslessly into 9 cohesive files under `compiler/src/` (`00_state`, `10_emit_helpers`, `20_lexer`, `30_symbols_expr`, `40_stmt_fn`, `50_emitters`, `60_repl`, `70_main`, `80_arm64`), deterministically assembled by `Makefile` into `build/stratac_all.core` with **bit-for-bit identical** `stratac` binary.
  - Removed duplicate `slice_ptr` from `std/wayland.core` (now imports `std.sys` and calls `sys.slice_ptr`); kept `std/atomic.core`'s public cross-platform `atomic.slice_ptr` (used by `suite/concurrency/thread_pool`, `examples/concurrency_demo.core`, and `tests/std/test_atomic.core`).
  - Added `j_begin_pretty(cmd, ok)` and `align8_val(p)` in `tools/strata_common.core`; adopted across `tools/strata_{fetch,mutate,pack,cli}.core` (byte-identical JSON output).
- **Round 41 — Core 4/5 hardening & zero-import `std.string` (`9ee563a`):**
  - `compiler/stratac.core`: added `scopes.loop_dep` + `emit_scopes_for_loop(g_loop_dep)` so `break`/`continue` unwind scopes opened inside the loop without touching outer scopes; added explicit compile error on `scope` nesting `>= 32`; clamped negative `len` to `0` in `slice_from_raw`; registered `slicevar` on UFCS/static struct methods returning `[]u8` (`lbl = p.label()`); rejected unknown or forward-declared struct methods in both expressions and statements instead of falling through.
  - `std/string.core`: replaced `import std.arena` with local zero-import `_wr8` (`__atomic_load`/`__atomic_store`), shrinking all 7 tools by `3 KB` each (`build/` `908K -> 890K` net).
  - `std/strbuf.core`: exact digit-count overflow check in `push_i64` (no false positive on exact fit).
  - `std/dict.core`: `slot_key`/`slot_val` now verify `state == 1` (return `0` on empty/tombstone slots).
  - `tools/strata_cli.core`: synced `strata features` JSON to include `std.flist`, `std.strlist`, and `std.strbuf` (`36` modules).
  - Added `scripts/test.sh` group **`[21/21]`** and updated `[14/21]` coverage baselines.
- **Round 40 — Core 4 & Core 5 documentation & verified runnable demos (`3f3e382`):**
  - Added `docs/CORE4_CORE5.md` (API tables, syntax notes, and side-by-side comparisons vs Python, Java, and Rust).
  - Added and verified `examples/core4_demo.core` and `examples/core5_demo.core` (`0` warnings under `--warn-unused`).
- **Round 39 — Core 5b: static UFCS Level A (`struct` + `fn Type.method`) & top-level `?` (`282aab0`):**
  - `compiler/stratac.core`: added `owner_sid_p1` / `ret_sid_p1` on `fns` (`0` = none, zero init bugs; free fn resolution and `ret_slice`/`ret_f64` ignore methods so `Point.free_val` never shadows `free_val`).
  - Supports `fn Type.method(self: Type, ...) [-> RetType]`, struct parameters (`p: Point`), struct returns of any field count (`1..N`) via hidden caller stack `out_ptr` (`[out_ptr - fi*8]`), `p.sum()` / `Point.sum(p)`, non-mutating `q = p.move(...)` / `r = Point.shifted(p, ...)`, and value-lowering statement `p.move(...)` → `p = Point.move(p, ...)` (aliasing-safe, zero `class`/`vtable`/RAII/heap).
  - Unified all 4 `?` sites into `emit_try_prop()` (tracks `g_in_fn`), running `emit_scopes()`/`emit_defers()` on unwind and exiting cleanly at top level (`Err(e)` → exit code `e`, `None` → exit code `1`).
  - Added `scripts/test.sh` group **`[20/20]`**.
- **Round 38 — Core 5a: friendly lists, `slice_from_raw`, `for ... in` iterators & `scope arena` (`1721605`):**
  - `compiler/stratac.core`: added `slice_from_raw(ptr, len) -> []u8` (works in expressions, call args, `return`, and slice assignments).
  - `std/strlist.core`: added `get(l, idx) -> []u8`; `std/strbuf.core`: added `slice(sb) -> []u8` (zero-copy views directly usable with `s == "lit"`, `print`, `string.*`, and `for ... in`).
  - `compiler/stratac.core`: extended `parse_for()` (0 new keywords, inline x86-64, `break`/`continue`/null-handle safe) with `for x in list(l)`, `for x in flist(l)` (`mark_fvar`), `for s in strlist(l)`, `for k, v in dict(d)` (tombstone-safe), `for ln in lines(doc)` (CRLF-safe), and `for part in split(s, delim)`.
  - `compiler/stratac.core`: added deterministic `scope a { ... }` block (`arena.mark` / `reset_to` on fall-through, nested scopes, and early `return`, TCO-guarded).
  - Extended `tests/std/test_{strlist,strbuf}.core` to assert `strlist.get` / `strbuf.slice`, added `scripts/test.sh` group **`[19/19]`**.
- **Round 37 — Core 4 ergonomics & homogeneous specialized lists (`c7a7f73`):**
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
