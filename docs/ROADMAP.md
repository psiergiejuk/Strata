# STRATA System Design & Roadmap (TODO)

This document defines the architectural boundaries of STRATA so the system stays **small, verifiable, and coherent** — never bloated.

### Design Discipline (3 Mandatory Filter Questions)
Before adding any new feature to STRATA, ask:
1. **Must it really be part of the language syntax?**
2. **Can it be built as a zero-bloat library on existing primitives?**
3. **Does it complicate the compiler, ABI, or explicit memory model?**

---

## Architectural Boundaries

| Layer / Component | Responsibility | Lives In |
|---|---|---|
| **Core Language (`Core 0..7`, native `Core 5 → Core 0`)** | Types, arenas (`table`/`buf`), `struct` (SROA), `enum`, `Result<T, E>`, `?`, `scope`, `for..in`, UFCS, effects (`@pure`, `@no_alloc`, `@no_io`, `@no_syscall`), W^X ELF64 | Self-hosted compiler (`compiler/src/*.core` → `build/stratac_all.core`) |
| **Quality Engine** | Native `test`, `assert`, `with mock`, doctests, `benchmark "..."` — **0 bytes** in production ELF64 | Core 4 → stripped before Core 3 |
| **Verification & X-Ray** | `strata xray` (layer lowering, SIMD proofs, Error Flow), `strata verify` (static proofs + tests + reproducible SHA-256) | Compiler CLI |
| **STRATA Shield** | Optional `--protect` pass (W^X-safe string obfuscation, symbol stripping), `strata sign` / `strata verify-sig` | Backend / Toolchain |
| **Agent Support** | `AGENTS.md`, `skills/strata/SKILL.md`, `strata features`, `strata check --json` | Repo + CLI |

---

## Roadmap & TODO

### v0.5 (Completed)
- [x] Unconditional W^X ELF64 (zero `RWX` code paths)
- [x] Stage 2 self-hosted `stratac` (`compiler/src/*.core` — W^X, `for`, `not`, `struct`, `defer`, `test`/`mock`, `import`, `match`, `[]u8` slices, `-g` bounds checks, AVX2 SIMD, `print("x={x}")`, `--xray`, bit-for-bit fixed point)
- [~] Effect contracts `@no_alloc`, `@no_io`, `@no_syscall`, `@pure`: **annotations accepted, enforcement not implemented** (`0.9.0`; only `@no_recurse` is actually verified — see [LANGUAGE_REFERENCE.md §8](LANGUAGE_REFERENCE.md#8-contracts-attributes--low-level-descent))
- [x] Zero-cost error model: `enum`, `Result<T, E>` in `(rax, rdx)`, `?`, `must_use`, `xray` Error Flow, `-g` Error Return Trace
- [x] Data-Oriented SoA: `table.min()`, `table.max()`, zero-alloc `table.filter(...).sum(...)` fusion
- [x] Agent-Ready Kit: `AGENTS.md`, `skills/strata/SKILL.md`, `strata features`, `strata check --json`
- [x] `strata verify` (Verification Report)
- [x] Native `benchmark "..."` blocks + `strata bench`
- [x] STRATA Shield v1 (`build --protect` W^X string encryption + `sign` / `verify-sig`)
- [x] Native Windows x64 PE32+ cross-compilation (`build --target windows-x86_64`, zero LLVM/MinGW, `KERNEL32.dll` IAT, W^X)

### v0.6 (Completed) — Type System, Modules, Universal Binary, GUI, IPC & 15-Project Suite
- [x] `Option<T>` (`Some(v)` / `None` / `match` / `?`, zero-cost dual-register `(rax, rdx)` ABI)
- [x] Project manifest (`strata.toml`) + project-aware CLI (`strata new` / `build` / `run` / `test` / `verify` / `clean`)
- [~] Lightweight compile-time resource ownership (`@must_close`): **parsed, not verified** — no leak diagnostic is emitted yet (`0.9.0`); 0 B runtime overhead holds
- [ ] Tuples `(T1, T2)` and explicit numeric casts (`as i64`, `as f64`, `as u8`)
- [x] Explicit symbol exports (`pub fn`), module privacy, collision-free prefixes, and `const`/`enum`/`struct` module exports
- [x] Whole-program BFS tree-shaking (unreachable functions and unused global `buf`/`table` arenas dropped before codegen)
- [x] `@target(linux)` / `@target(windows)` conditional compilation + explicit Windows `extern "<DLL>" fn ...` Win64 ABI thunks with dynamic PE32+ IAT
- [x] Registry-free package manager (`strata.toml [dependencies]` with `path` and `git`+`rev`+`sha256`, `strata fetch`, `strata.lock`)
- [x] AVX2 `vpbroadcastq` scalar constant RHS in `table.count(col op CONST)` + portable Windows `GetCommandLineA` (`os.argc()`/`os.argv()`)
- [x] **Platform Abstraction (Linux + Windows x86-64)**:
  - [x] Multi-DLL PE32+ IAT (`KERNEL32.dll`, `USER32.dll`, `GDI32.dll`, selective per-symbol imports)
  - [x] Full Windows x64 runtime parity (`VirtualFree`, string interpolation, `SysWriteSlice`, `SysSleepMs`, `SysMonotonicNs`, file I/O)
  - [x] Multi-target CLI (`strata build --target linux-x86_64` / `windows-x86_64` / `universal-x86_64` / `all`)
- [x] **SUEF v1 (STRATA Universal Executable Format)**:
  - [x] 1-file native Linux + Windows x86-64 binary: valid W^X PE32+ (`STRATA\x01\x00` at offset `0x40`) + indexed ELF64 overlay + SHA-256 slice table (`strata inspect`, `strata exec`)
  - [x] Extensible slice table (future `linux-arm64`, `freebsd-x86_64`, `macos-arm64`)
  - [x] Linux `binfmt_misc` + `memfd_create` launcher (`scripts/install-binfmt.sh`, priority over `wine.conf`)
- [x] **`std.ui` v1 (Zero-Libc Native GUI + Built-in Headless Tests + JSON `ui.dump()`)**:
  - [x] Arena-backed widget tree (`Window`, `VBox`, `HBox`, `Label`, `Button`, `Input` with mid-text cursor/key-repeat, `Checkbox`, `List`, modal `Dialog`) + pure-STRATA XRGB8888 renderer & 5×7 bitmap font
  - [x] Built-in Headless backend in `strata test` (clicks, typing, visibility, overlap/bounds assertions, pixel snapshots, JSON `ui.dump()` — 0 external libs)
  - [x] Native display bridges: Linux **Wayland** (`std.wayland`, `wl_shm` + `xdg_wm_base` + `wl_pointer` + `wl_keyboard`, zero `libc`) & Windows **Win32** (`USER32.dll`/`GDI32.dll StretchDIBits`)
- [x] **100% Zero-Python Native Toolchain (`compiler/src/*.core` + `tools/`):**
  - [x] `tools/strata_exec.core` (pure-STRATA SUEF v1 loader `memfd_create`+`execveat` & JSON `--inspect`, **50.6× faster** than Python, FIPS 180-4 SHA-256)
  - [x] `tools/strata_pack.core` (pure-STRATA streaming SUEF v1 packer byte-identical to Python + RFC 4231 HMAC-SHA256 `sign`/`verify-sig`)
  - [x] `compiler/src/*.core` (`build/stratac_all.core`): `core1 fn`, W^X Windows PE32+ (`--target windows-x86_64`), SHM IPC + OS threads + time intrinsics, `enum`, zero-cost `Result<T, E>` + `?`, and `--json` (compiles itself bit-for-bit, all `tools/*.core`, and `examples/ipc_demo.core` with zero Python)
- [x] **Unified STRATA JSON Protocol (`schema_version: "1.0"`, `ok`, stable error codes `E1001`–`E9004`)** across all CLI commands (`check`, `build`, `test`, `verify`, `mutate`, `bench`, `xray`, `inspect`, `sign`, `verify-sig`) + `defer` inside `test "..."` blocks
- [x] **First-Class Language-Level Mutation Testing**:
  - [x] `@mutate` / `@mutate(N)` function contracts enforced automatically during `strata test` + whole-file `strata mutate [--json]` (0 bytes in production)
- [x] Standard library expansion:
  - [x] `std.string` (zero-alloc `trim`, `starts_with`, `ends_with`, `contains`, `index_of_byte`, `parse_i64`, ASCII helpers)
  - [x] `std.collections` (zero-alloc primitives for arena-backed hash maps, ring buffers, 64-bit bitsets, `popcount64`)
  - [x] `std.path` (zero-copy `is_abs`, `basename`, `dirname`, `ext`, `has_ext`)
  - [x] `std.process` (direct Linux `pid`, `ppid`, `uid`, `euid`, `gid` via inline `core1`)
  - [x] `std.crypto` (`const_time_eq`, `fnv1a_64`, `djb2`, `xor_checksum`, kernel CSPRNG `random_i64` via `/dev/urandom`; audited FFI for AEAD/Ed25519 still planned)

### v0.7 (Completed) — Concurrency, Modularity, M1–M4 Ergonomics & Native W^X REPL
- [x] OS Threads (`thread_spawn` / `thread_join`: Linux `clone` + `futex`, Windows `CreateThread` + `WaitForSingleObject` — zero libc)
- [x] `std.atomic` (hardware lock-free `lock xadd`, `lock cmpxchg`, `mfence` on Linux + Windows)
- [x] Subprocess & Multiprocessing (`process.run` on Linux+Windows, `process.fork` / `process.wait`)
- [x] `std.ipc` (hardened 64 B cache-line-padded Lock-Free Shared Memory Ring Buffer: Linux `MAP_SHARED`, Windows `CreateFileMappingA` + `MapViewOfFile`, handle/magic validation, hybrid spin+sleep ~0% idle CPU, `pop_timeout`, `close` wakeup)
- [x] **M1 — Stage 2 Parity (`stratac`) & `%` Modulo:** `15/15` `suite/` `run` + `--test` parity, `@target(linux|windows)`, `pub fn`, Linux `extern` skipping, integer `%` modulo (C/x86 `idiv` semantics)
- [x] **M2 — Core 4 Ergonomics (0 B Core 0–2 cost):** `{expr}` interpolation inside `print(...)`, `if ... { ... } else { ... }` expressions (including `else if`), implicit `exit(0)`, `strata run`
- [x] **M3 — Opt-In Arena & Stdlib Batteries (0 B when unused):** `std.arena`, `std.list`, `std.dict`, `std.file` (`can_read`, `write_text`, `append_text`, `write_exec`), `std.string` (`eq`, `index_of`, `trim_left`, `trim_right`, `count_parts`, `split_nth`)
- [x] **M4 — Native W^X In-Memory REPL (zero VM, zero `libc`):** atomic `__sys_wx_exec(code_ptr, size, arg0)` (`RW → RX → call → RW`, never `RWX`, `-1` on Windows/invalid args), `stratac --repl` *(removed in v0.9.1 — budget G7; `strata repl` = REPL v4)*, `strata repl`
- [x] Stage 2 `[]u8` fat returns from functions & module-scoped `mod_id` dispatch
- [x] Channels (`std.channel`) & synchronization primitives (`std.sync`: `Mutex`, `RwLock`, `Semaphore`, `WaitGroup`, `Once`, `Condvar`, `Barrier`) built on explicit arenas
- [x] Core 5a collection/text loops: `for x in list(l) / flist(l) / strlist(l) / lines(doc) / split(s, d)` and `for k, v in dict(d)` (plus `scope a { ... }` deterministic arena rewind)
- [ ] Sugar `with arena { ... }` / `scope arena(N) as a { ... }` (intentionally deferred; keep explicit `a = arena.new(N)` + `scope a { ... }` + `arena.destroy(a)`), `std.os.args()` slice list
- [ ] Arena ownership rules for safe sharing across threads (no data races on mutable `table`/`buf`)
- [ ] `parallel for i in a..b` over disjoint SoA table chunks

### v0.9 (Released — `0.9.0`, 2026-12-25) — Structured Diagnostics, 2D Game Stdlib, Android Vulkan, Core 4/5 & Core 8 -> Level 8
- [x] Structured compiler diagnostics (`compiler/src/31_diag.core`): error codes (`E1001`, `E2001`–`E2006`, `E2008`), Levenshtein "did you mean" suggestions, unclosed delimiter line hints, argument-count checks, JSON diagnostics in `strata build`/`verify`/`bench`/`run`, and LSP hint forwarding
- [x] Optimizer v1.2: Core 2 Function Inlining, Constant Folding/Propagation, Algebraic Simplification, Strength Reduction, DCE, Direct & Additive TCO, Global Arena Base Hoisting (LICM), leaf caller-saved `rdi`/`rsi` allocation, and Core 1 `CmpImm`/`CmpReg`/`AddReg` peepholes (Stage 0 baseline in git tag `legacy-python-stage0`)
- [x] 15-Project STRATA Suite (`suite/`): Performance, Applications, Concurrency, Platform, Quality, GUI, and Toolchain/Agent benchmarks with `suite/run_suite.py`
- [x] Runtime `CPUID` auto-dispatch (AVX2 fast path with automatic scalar fallback on older x86-64 CPUs)
- [x] Native W^X REPL v2 (persistent JIT functions, recursion, loops, `:fns`, `:load`, `:disasm`, div-by-zero frame unwind)
- [x] Experimental `linux-arm64` AAPCS64 ELF64 subset (`--target linux-arm64` / `--arm64`, W^X `EM_AARCH64=183`; verified via simulator — hardware/`qemu-aarch64` test still pending)
- [x] Core 4 & Core 5 (`docs/CORE4_CORE5.md`): `std.flist`/`strlist`/`strbuf`, `dict` iteration, zero-import `std.string`, `unwrap_or`/`unwrap_err`/`expect`, `s == "lit"`, `slice_from_raw`, `for ... in` collections/text, `scope a { ... }` (incl. `break`/`continue` unwind, `-g` `0xDD` poison, slice-escape warnings), nominal handle types (`type Name = i64`), static UFCS Level A, top-level `?`
- [x] Modularized compiler source (`compiler/stratac.core` split into 10 cohesive files under `compiler/src/*.core` incl. `35_simd_kernels.core`, bit-identical `stratac`) & `tools/strata_common.core` JSON/alignment helpers
- [x] Static stack budget (`--stack-budget`, `@no_recurse`), `STRACAP` syscall/capability trailer, `--emit-seccomp`, `strata fuzz`, and `strata verify` policy enforcement
- [x] **Core 8 / Level 8** (`docs/CORE8.md`): `block` + obligatory `@rate(in:, out:)` + `|>` pipelines with static `E8020`/`E8021`/`E8024`/`E8025` checks, `Outcome[i64]` tri-state (`Ok`/`Buffered`/`Dropped`) with implicit tag propagation, `match` over the tri-state, `needs`/`emits` per block and two-signal `takes` as design (§14–§15), `std.blocks` **117-block** starter library (incl. 8 per-instance `*_h` variants and 9 service blocks: CSV/JSON/HTTP, clock, queue), 14 runnable pipelines in `examples/level8/`
- [x] **Core 8 hardening (`v0.9.2`)**: per-instance block state (`*_h` with an `i64` handle, no new syntax), `@rate` class carried by the value (through locals and `?`, closing the last `E8020` hole), 9 service blocks that parse CSV/JSON/HTTP and hold a real clock queue, and `E8025` — `[]u8` (2 stack slots) vs `i64` (1) mismatch is now a compile error instead of a silent wrong value or a vanished `match`
- [ ] **Core 8 next**: `emits`/`takes` enforcement (`E8030`), `struct`-by-value through `block` parameters and returns, then decide whether `std.blocks` stays a 117-shape catalogue or shrinks to 8–10 production blocks with the rest moved to `examples/`
- [x] Zero-GC Tensor, Autograd & Opt-In Vulkan Compute: `std.tensor` (3-tier AVX-512 / AVX2+FMA / SSE2 `f64`/`f32`/`bf16`/`fp16`, autograd, `.stw` checkpoints, Conv2D, Transformer), `std.spirv` (pure-STRATA SPIR-V 1.3 compute, SDF UI batch & textured rotated sprite emitters), `std.vulkan` (`--vulkan` opt-in GPU compute while default builds remain `PT_INTERP`-free)
- [x] Zero-libc `@no_alloc` 2D Game Dev Stdlib & Vulkan Instanced Batching: `std.tween`, `std.physics2d`, `std.particles`, `std.game` (`64 B` SSBO packers matching `emit_ui_batch_*` and `emit_sprite_uv_*`), `examples/game_platformer_demo.core`, [docs/GAME_TUTORIAL.md](GAME_TUTORIAL.md), and live 6-widget alpha-blended SSBO instanced rendering in `examples/android_ui/native_vulkan.core`
- [ ] General loop auto-vectorization + loop-aware register allocation (close the remaining `matmul`/`memory_bw` gap vs `gcc -O2` / `rustc -O`)
- [ ] Memory Layout Report in `strata xray` (struct/table byte size, stride, 64 B cache-line estimate, padding diagnostics)
- [x] **Struct-by-value parameters and struct returns** — returns since `v0.9.31` (hidden `sret`
  pointer), parameters and value copies since `v0.9.106` (issue #8 step 1): `q = p` copies the fields
  into fresh frame slots, `fn take(p: Point)` / `p.plus(q)` / `take(Point(1, 2))` pass a real value,
  and type mixing is a precise `E2052`. No ABI change, no heap — a struct is its fields in
  consecutive slots. Function pointers landed in `v0.9.107`
  (`fn(...)` types, address of a function, indirect call, callbacks, `E2053`); the `f64`
  aggregate-tag bug was fixed in `v0.9.109` (field loads now carry their type). Still missing in this
  area: fn pointers on `linux-arm64`/`esp32-c3`, and closures.
- [ ] Hardware security hardening: Intel CET (`endbr64` landing pads) alongside unconditional W^X / `NX_COMPAT`
- [ ] STRATA Shield v2: `@protect("vm")` Core 2 bytecode micro-VM for selected commercial functions (100% W^X)
- [ ] Quality Engine v2: `property "..."` (deterministic PRNG + shrinking) and `fuzz "..."`
- [x] Thin MCP Server & LSP wrapping `strata check --json`, `strata features`, and `strata xray`
  (shipped: `build/strata-mcp`, `build/strata-lsp` — 14 LSP capabilities, see
  [TOOLS_REFERENCE.md](TOOLS_REFERENCE.md) §9)
- [x] Full self-hosted bootstrap: Stage 0 Python archived to git tag `legacy-python-stage0`, official **12 core + 2 adapter = 14-binary** zero-Python toolchain (`make bootstrap` / `make promote`; G2 verifies all 14)
- [x] Strict-onion `Core 0..7` classifier & enforcer (`docs/CORE_LEVELS.md`, `fbdc4cb`): modular `build/strata-core-level` (`_patterns`, `_rules`), `strata core-level` CLI (`32` commands), live `strata-lsp` diagnostics (`E6000`–`E6010`/`E6900`), `make test-core-levels` CI gate (`287` assertions, `96/100` mutants, `20/20` meta-mutants), `43` runnable examples + 6-layer `onion_app`, `std.arena.alloc_local`, `core1 fn +=`, `61/61 std/*.core` clean under `--check-imports`, ABA-safe tagged freelist (`arc_alloc`/`arc_release`) & `sso_hash_full` in `exp/core67/`
- [x] Standalone `Core 7 → Core 6 → Core 5` lowering pass (`tools/strata_c67.core` + `strata_c67_scan.core` + `strata_c67_rt.core` → `build/strata-c67`, `make test-c67` `11/11`, transparent CLI auto-lowering via `tools/strata_cli_c67.core`): lowers `class`, `value class`, `soa class`, `interface` (with `E6702`), LIFO `with` RAII, `??`, `@shared` lazy auto-ARC + explicit-pool slab ARC, `weak`, `borrow`, `@no_rc` (`E7001`), and `fused` zero-alloc pipelines to strict `Core 5` without exceeding G7 `stratac <= 656K`
- [x] Native ELF64 `-g` `.symtab` + DWARF v4 `.debug_line` + Linux `ptrace` debugger (`tools/strata_debug_ptrace.core`, Core 6/7 `--linemap`, automatic crash reports) & `std.log` file rotation/tags (`open_file`, `strata log stats/clear/tail --tag --level --grep`)
- [ ] Direct in-`compiler/src/` `Core 6/7` lowering + open `.rodata` `vtable` + automatic method/RC inlining + CoW/SSO sugar (requires raising G7 beyond `stratac <= 656K`)
- [x] Pure-STRATA `.spkg` package manager & Alwaysdata-ready static registry (`docs/PACKAGES.md`): `std.spkg`, `strata-pkg`, SemVer 2.0.0 ranges, BFS transitive deps with cycle/conflict checks, HMAC-SHA256 `index.json.sig`, `sync`/`update`/`add`/`remove`/`list`/`tree`/`cache`/`search`/`pkg`
- [x] Package Manager v2: **Ed25519 asymmetric registry signing** (shipped: `strata pkg keygen`,
  `ed25519-priv:`/`ed25519-pub:` signatures computed in pure `std.crypto`, downgrade to HMAC rejected —
  see [PACKAGES.md](PACKAGES.md))
- [ ] Package Manager v2, remaining: `.spkg` payload compression, Windows backend,
  `strata pkg publish` (`scp`/`rsync`), consolidation of `tools/strata_fetch.core` into
  `tools/strata_pkg.core`
