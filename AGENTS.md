# STRATA — Agent Instructions

You are working with **STRATA**, a layered native programming system (`Core 0..8` strict onion (pipelines above `Core 7`): `Core 5` ergonomic layer + `Core 4 → Core 3 → Core 2 → Core 1 → Core 0 → Linux ELF64 / Windows PE32+ / SUEF v1 Universal Binary`, zero `libc`, `.core` source files; `Core 6/7` compile via standalone `build/strata-c67` lowering `Core 7 → Core 6 → Core 5` + `strata-core-level` rules + `exp/core67/` benchmarks).

## Golden Rules (Read First)

1. **Do NOT assume Rust, C, Zig, or Python syntax.** Run `./strata features` first to see the exact JSON manifest of implemented features (`0.9.110`, **35** CLI commands) and available `std.*` modules (**72** modules incl. `std.blocks`, `std.cuda`, `std.env`, `std.sho`, `std.tensor_gpu`, `std.text_input`, `std.window`, `std.xla`).
2. **No semicolons (`;`)** in idiomatic STRATA code — use newline-delimited uniform brace syntax (`{ ... }`).
3. **100% explicit memory in `Core 0–5` (zero tracing GC at any level)** — no GC and no implicit `malloc` in `Core 0–5` (`table` SoA/AoS, `buf`, opt-in `std.arena` incl. non-atomic `arena.alloc_local`, `defer`); `Core 6` stays GC-free with explicit arena + `deinit`; `Core 7` adds deterministic slab ARC + Perceus reuse (still no tracing GC/STW).
4. **Never guess whether code compiles** — always verify with `./strata check --json <file.core>`, check layer caps/onion imports with `./strata core-level --check-imports --json <file.core>`, run tests with `./strata test --json <file.core>`, check test strength with `./strata mutate --json <file.core>`, and inspect lowering/guarantees with `./strata xray --json <file.core>`. All CLI commands emit the unified **STRATA JSON Protocol** (`schema_version: "1.0"`, `ok`, `command`, stable error codes `E1001`–`E9004`, plus `E6000`–`E6010`/`E6900` from `strata-core-level`).

## Key Documentation & Verified Examples

- Core 0–8 levels: `Core 0–7` strict onion + enforcer, `Core 8` pipelines (`block`/`@rate`/`|>`, `E8020`–`E8024`, checked and lowered by `stratac`) (`strata-core-level`, `@core(N)`, `E6000`–`E6010`/`E6900`): [docs/CORE_LEVELS.md](docs/CORE_LEVELS.md) · [docs/CORE6_CORE7.md](docs/CORE6_CORE7.md) · [docs/CORE_LEVELS_REVIEW.md](docs/CORE_LEVELS_REVIEW.md)
- Package Manager & Alwaysdata-ready static registry (`.spkg`, SemVer 2.0.0, transitive deps, Ed25519 & HMAC-SHA256 signing): [docs/PACKAGES.md](docs/PACKAGES.md)
- Architectural & memory contract: [docs/CORE2_CONTRACT.md](docs/CORE2_CONTRACT.md)
- Core 4 & Core 5 guide (vs Python, Java & Rust): [docs/CORE4_CORE5.md](docs/CORE4_CORE5.md)
- Language tutorial (full guide): [docs/TUTORIAL.md](docs/TUTORIAL.md)
- 2D game-dev tutorial (`std.game`, `std.physics2d`, `std.particles`, `std.tween`, `std.spirv` 64 B instancing): [docs/GAME_TUTORIAL.md](docs/GAME_TUTORIAL.md)
- Procedural agent skill: [skills/strata/SKILL.md](skills/strata/SKILL.md)
- Android `android-arm64` static ELF64 & zero-Kotlin `NativeActivity` CPU/Vulkan SDF UI (`ADRP+ADD` PIC, `std.spirv` batching): [docs/ANDROID.md](docs/ANDROID.md) · [docs/ANDROID_VULKAN.md](docs/ANDROID_VULKAN.md)
- Code review, bug hunt & anti-monster/duplication audit: [docs/CODE_REVIEW.md](docs/CODE_REVIEW.md)
- ESP32-C3 bare-metal RV32IM target (`--target esp32-c3` / `--rv32`, zero-C `0xE9` image): [docs/ESP32.md](docs/ESP32.md)
- System roadmap & boundaries: [docs/ROADMAP.md](docs/ROADMAP.md)
- Verified runnable examples (all CI-checked): `examples/`
  - Telemetry / SIMD / `Result`: `examples/telemetry_engine.core`
  - Testing & mocking: `examples/testing_demo.core`
  - Native GUI (Linux Wayland + Windows Win32 + Headless UI tests + JSON `ui.dump()`): `examples/ui_notes_app.core`, `examples/ui_dashboard_app.core`
  - 2D Games (Zero-libc `@no_alloc` platformer, Wayland Breakout, PNG/WAV/SSBO): `examples/game_platformer_demo.core`, `examples/strata_hop.core`, `examples/breakout_2d.core`
  - OS Threads, Hardware Atomics & Subprocess: `examples/concurrency_demo.core`
  - Lock-Free Shared Memory IPC (`std.ipc`, `@must_close`, `pop_timeout`, `fork` + threads): `examples/ipc_demo.core`
  - Zero-libc HTTP server: `examples/http_server.core`
  - M1–M3 Ergonomics & opt-in arena stdlib (`%`, `if/else` expressions, `print("{expr}")`, `std.arena`, `std.list`, `std.dict`, `std.file`, `std.string`): `examples/ergonomics_demo.core`
  - M4 Atomic W^X native code execution (`__sys_wx_exec`, strict `RW → RX → call → RW`): `examples/wx_exec_demo.core`
  - Zero-GC Tensors, Autograd & Opt-In Vulkan Compute (`std.tensor`, `std.spirv`, `std.vulkan`, `--vulkan`): `examples/tensor_bench.core`, `examples/vulkan_bench.core`
  - Zero-Python Native Toolchain: `compiler/src/*.core` → `build/stratac_all.core` (Stage 2 self-hosted compiler: Linux ELF64 + Windows PE32+ + `block`/`@rate`/`|>` lowering), `tools/strata_exec.core` (~13 KB SUEF v1 loader/inspector), `tools/strata_pack.core` (~19 KB SUEF v1 packer + HMAC-SHA256 signer/verifier)
  - Core 0–7 strict onion examples & 6-layer project: `examples/levels/` (`43` single-file demos: `2` each for `C0–C1`, `6` each for `C2–C4`, `7` each for `C5–C7`) and `examples/levels/onion_app/` (`Core 7 → 6 → 5 → 4 → 3 → 2`)
  - **15-Project STRATA Suite (`suite/`, all with `strata.toml`, `@mutate(100)`, W^X & CI-verified)**:
    - Performance (optional external benchmark runner `python3 suite/run_suite.py`; CLI/CI itself is strictly zero-Python per G1): `suite/performance/{matmul,soa_vs_aos,hash_table,sorting,memory_bw}/`
    - Applications & Concurrency: `suite/applications/{csv_analytics,log_analyzer,mini_kv_db}/`, `suite/concurrency/{thread_pool,ipc_pipeline}/`
    - Platform, Quality, GUI & Agent: `suite/platform/universal_cli/`, `suite/quality/{json_fuzz,contract_fortress}/`, `suite/gui/notes_app/`, `suite/toolchain/agent_challenge/`

## Standard Agent Workflow

1. Run `./strata features` to check supported features (`0.9.110`, **35** CLI commands incl. `core-level`, `fuzz`, `fmt`, **72** `std.*` modules (incl. the 117-block `std.blocks`, `std.cuda`, `std.sho`, `std.tensor_gpu`, `std.window`, and `std.xla`), targets incl. `linux-arm64`, `android-arm64`, `esp32-c3`, opt-in `--vulkan` / `--cuda` compute).
2. Scaffold a project with `./strata new <name>` (creates `strata.toml` + `main.core`) or edit `.core` code using verified patterns from `skills/strata/SKILL.md`, `docs/CORE4_CORE5.md`, `docs/CORE_LEVELS.md`, `docs/PACKAGES.md`, `examples/`, and `suite/`.
3. Inside a `strata.toml` project, omit file arguments: `./strata sync --json`, `./strata update [pkg] --json`, `./strata list`/`tree`, `./strata cache [path|list|clean]`, `./strata fetch --json`, `./strata check --json`, `./strata core-level --check-imports --json`, `./strata test --json`, `./strata verify --json`, `./strata build --json`, `./strata clean --json`. The current workspace has `120` test files and `414` discovered tests (`./strata test --all` reports `408/414` passed in this restricted environment; `test_net` requires socket behavior unavailable here). Run `./strata test --coverage --all`, `./strata test --full --all --json` (`327/341` mutants = `95.8%`, `39` configured files), `make test-core-levels` (`287` assertions, `96/100` mutants, `20/20` meta-mutants), `make test-c67` (`14` assertions incl. `examples/c67/`, weak ABA, `E7099`, field-assignment block boundaries, transparent CLI & `universal-x86_64` auto-lowering), and inspect logs/project status via `./strata log` and `./strata dev`.
4. Use `Option<T>` (`Some(v)` / `None` / `match` / `?`) for optional values, `Result<T, E>` (including standalone `foo()?`, top-level `?`, lazy `unwrap_or(r, fb)`, `unwrap_err(r)`, `expect(r, "msg")`) for typed errors, `s == "lit"` / `s != "lit"` / `"lit" == s` for `[]u8` slicevars/params, `slice_from_raw(ptr, len)` (plus zero-copy `strlist.get` / `strbuf.slice`), `for x in list(l)` / `flist(l)` / `strlist(l)` / `lines(s)` / `split(s, d)` and `for k, v in dict(d)`, `scope a { ... }` for scoped arena reset, static UFCS Level A (`fn Point.move(self: Point, ...) -> Point`, `p.move(...)` value-lowering, `q = p.move(...)`, `Point.sum(p)`), `arena.alloc_local(a, size)` (non-atomic Core 6 bump, zero `mfence`), `core1 fn` `rax += rdi|rsi|rdx|rcx`, `@must_close` + `defer` for resource handles, `pub fn` for module exports, `@target(linux)`/`@target(windows)` for OS-specific code, `extern "<DLL>" fn ...` for direct Windows DLL calls, `if ... { ... } else { ... }` expressions, `{expr}` inside `print(...)`, zero-heap `fmt(dst, cap, "...{expr}...")`, multi-pattern `match` (`case 1 | 2`, `case "a" | "b"`), built-in `buf.ptr` (no `slice_ptr` wrapper needed), implicit `exit(0)`, and opt-in `std.arena`/`std.list`/`std.flist`/`std.strlist`/`std.strbuf`/`std.dict`/`std.file`/`std.string` (0 B overhead when unused).
5. Launch the native REPL v4 on Linux with `./strata repl` (`build/strata-repl`; zero `libc`, static W^X, raw `termios` line editor with `↑/↓`/Tab, full Core 0..7 via `stratac` + `strata-c67`, rollback, 256 KB `:load`, `:save`/`:time`/`:type`/`:del`/`:history`/`:imports`/`:decls`; the legacy in-memory W^X JIT REPL v3 (`--jit`, `stratac --repl`) was **removed in v0.9.1** — both entry points now fail honestly instead of silently falling back; falls back to `./strata run` off Linux).
6. Run whole-file mutation testing with `./strata mutate --json <file.core>`, check unused imports with `./strata check --warn-unused <file.core>`, and enforce `@mutate(100)` contracts automatically via `./strata test --json` (`gui_test` runs under `--tag gui`).
7. Build single-target or 1-file universal executables:
   - Linux ELF64: `./strata build <file.core> -o app`
   - Windows PE32+: `./strata build --target windows-x86_64 <file.core> -o app.exe`
   - 1-file SUEF v1 Universal Binary: `./strata build --target universal-x86_64 <file.core> -o app.exe` (`./strata inspect --json app.exe`, `./strata exec app.exe`).
   - Experimental Linux ARM64 AAPCS64 ELF64 backend: `./strata build --target linux-arm64 <file.core> -o app.arm64` (W^X; unsupported constructs fail with `E9001`). Cross-compilation checks run in the standard suite; native self-hosting and Android device execution are recorded in `CHANGELOG.md` but are not yet recurring CI gates. See `docs/COMPATIBILITY.md` for the verification levels.
8. Use `./strata xray --json <file.core>` to verify AVX2 SIMD vectorization, Optimizer v1.2 transformations, and zero-cost `Result` Error Flow.

## Common Syntax Traps (Avoid These)

- **`match` uses braces without `=>` or commas:** write `Ok(v) { ... }`, `Some(v) { ... }`, `case 25 { ... }`, `else { ... }` (never `=>`).
- **`%` modulo follows C/x86 `idiv` truncation-toward-zero semantics:** integer-only (`f64` disallowed), and constant `% 0` is rejected at compile time.
- **`table.count(...)` supports only `>`, `<`, and `==`** (not `>=`, `<=`, or `!=`). Scalar constants must fit signed `i64`.
- **`?` only wraps function calls** (`foo()?` / `mod.foo()?`), not variables (`m?`), and cannot mix `Option<T>` with `Result<T, E>`.
- **Avoid passing inline sub-slices (`buf[a..b]`) directly into arbitrary expressions** (use named `sl = buf[a..b]` bindings where supported).
- **Nominal handle types (`type Name = i64`) are module-scoped and distinct** (`arena.Arena`, `list.List`, `dict.Dict`, `flist.FList`, `strlist.StrList`, `strbuf.StrBuf` — zero runtime cost; `0` literal remains valid).
- **`break`/`continue` unwinds `scope` arenas opened inside the loop, not `defer`.** Under `-g`, `scope` exit poisons freed arena bytes with `0xDD` (0 B overhead under `--release`), and returning or assigning a scope-backed `[]u8` slice to an outer variable emits a compile-time warning.
- **Core 6/7 syntax (`class`, `value class`, `soa class`, `interface`, `deinit`, `with`, `weak`, `@shared`, `borrow`, `@no_rc`, `fused`, `??`):** `strata build`/`run`/`check`/`test`/`debug`/`repl` auto-lower Core 6/7 transparently through `build/strata-c67` (`Core 7 → Core 6 → Core 5`, keeping `stratac <= 656K` G7); when invoking `stratac` directly, run `./build/strata-c67 <in.core> -o <out.core>` first (`--target=core5|core6`, `--check`, `--json`, `make test-c67`).
- **Stage 2 `stratac` (`compiler/src/*.core` → `build/stratac_all.core`) reaches `15/15` `suite/` parity (`--test` & run), emits `-g` ELF64 `.symtab` + DWARF v4 `.debug_line`, supports `[]u8` fat returns (`std.string.trim`/`trim_left`/`trim_right`/`split_nth`), module-scoped `mod_id` dispatch, standalone `__atomic_*`/`__sys_*` statements, and accurate `INT64_MIN` printing:** `make bootstrap` builds all **14** static zero-`libc` binaries (`+strata-core-level`, `+strata-c67`, `+strata-repl`, gated by G2; `strata-lsp` emits live `source: "strata-core-level"` diagnostics). When invoking `stratac` directly, pass `--windows` (not `--win`) and put flags before `<input.core> <output_bin>` (or use `./strata build --native`).
