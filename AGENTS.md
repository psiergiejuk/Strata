# STRATA — Agent Instructions

You are working with **STRATA**, a layered native programming system (`Core 4 → Core 3 → Core 2 → Core 1 → Core 0 → Linux ELF64 / Windows PE32+ / SUEF v1 Universal Binary`, zero `libc`, `.core` source files).

## Golden Rules (Read First)

1. **Do NOT assume Rust, C, Zig, or Python syntax.** Run `./strata features` first to see the exact JSON manifest of implemented features and available `std.*` modules.
2. **No semicolons (`;`)** — STRATA uses newline-delimited uniform brace syntax (`{ ... }`).
3. **100% explicit memory** — no GC, no implicit `malloc`. Use `table` (SoA/AoS), `buf`, and `defer`.
4. **Never guess whether code compiles** — always verify with `./strata check --json <file.core>`, run tests with `./strata test --json <file.core>`, check test strength with `./strata mutate --json <file.core>`, and inspect lowering/guarantees with `./strata xray --json <file.core>`. All CLI commands emit the unified **STRATA JSON Protocol** (`schema_version: "1.0"`, `ok`, `command`, stable error codes `E1001`–`E4001`).

## Key Documentation & Verified Examples

- Architectural & memory contract: [docs/CORE2_CONTRACT.md](docs/CORE2_CONTRACT.md)
- Language tutorial (full guide): [docs/TUTORIAL.md](docs/TUTORIAL.md)
- Procedural agent skill: [skills/strata/SKILL.md](skills/strata/SKILL.md)
- System roadmap & boundaries: [docs/ROADMAP.md](docs/ROADMAP.md)
- Verified runnable examples (all CI-checked): `examples/`
  - Telemetry / SIMD / `Result`: `examples/telemetry_engine.core`
  - Testing & mocking: `examples/testing_demo.core`
  - Native GUI (Linux Wayland + Windows Win32 + Headless UI tests + JSON `ui.dump()`): `examples/ui_notes_app.core`, `examples/ui_dashboard_app.core`
  - OS Threads, Hardware Atomics & Subprocess: `examples/concurrency_demo.core`
  - Lock-Free Shared Memory IPC (`std.ipc`, `@must_close`, `pop_timeout`, `fork` + threads): `examples/ipc_demo.core`
  - Zero-libc HTTP server: `examples/http_server.core`
  - Zero-Python Native Toolchain: `compiler/stratac.core` (Stage 2 self-hosted compiler: Linux ELF64 + Windows PE32+), `tools/strata_exec.core` (~13 KB SUEF v1 loader/inspector), `tools/strata_pack.core` (~19 KB SUEF v1 packer + HMAC-SHA256 signer/verifier)
  - **15-Project STRATA Suite (`suite/`, all with `strata.toml`, `@mutate(100)`, W^X & CI-verified)**:
    - Performance (`python3 suite/run_suite.py`): `suite/performance/{matmul,soa_vs_aos,hash_table,sorting,memory_bw}/`
    - Applications & Concurrency: `suite/applications/{csv_analytics,log_analyzer,mini_kv_db}/`, `suite/concurrency/{thread_pool,ipc_pipeline}/`
    - Platform, Quality, GUI & Agent: `suite/platform/universal_cli/`, `suite/quality/{json_fuzz,contract_fortress}/`, `suite/gui/notes_app/`, `suite/toolchain/agent_challenge/`

## Standard Agent Workflow

1. Run `./strata features` to check supported features (`Option<T>`, `Result<T, E>`, `@must_close`, `strata.toml`), targets, and `std.*` modules.
2. Scaffold a project with `./strata new <name>` (creates `strata.toml` + `main.core`) or edit `.core` code using verified patterns from `skills/strata/SKILL.md`, `examples/`, and `suite/`.
3. Inside a `strata.toml` project, omit file arguments: `./strata fetch --json`, `./strata check --json`, `./strata test --json`, `./strata verify --json`, `./strata build --json`, `./strata clean --json`.
4. Use `Option<T>` (`Some(v)` / `None` / `match` / `?`) for optional values, `Result<T, E>` (including standalone `foo()?`) for typed errors, `@must_close` + `defer` for resource handles, `pub fn` for module exports, `@target(linux)`/`@target(windows)` for OS-specific code, and `extern "<DLL>" fn ...` for direct Windows DLL calls.
5. Run whole-file mutation testing with `./strata mutate --json <file.core>` and language-level `@mutate(100)` contracts automatically via `./strata test --json`.
6. Build single-target or 1-file universal Linux+Windows executables:
   - Linux ELF64: `./strata build <file.core> -o app`
   - Windows PE32+: `./strata build --target windows-x86_64 <file.core> -o app.exe`
   - 1-file SUEF v1 Universal Binary: `./strata build --target universal-x86_64 <file.core> -o app.exe` (`./strata inspect --json app.exe`, `./strata exec app.exe`).
7. Use `./strata xray --json <file.core>` to verify AVX2 SIMD vectorization, Optimizer v1.2 transformations, and zero-cost `Result` Error Flow.

## Common Syntax Traps (Avoid These)

- **`match` uses braces without `=>` or commas:** write `Ok(v) { ... }`, `Some(v) { ... }`, `case 25 { ... }`, `else { ... }` (never `=>`).
- **No `%` modulo operator:** compute remainders with `x - (x / d) * d` or bitmasks (`x & (pow2 - 1)`).
- **`table.count(...)` supports only `>`, `<`, and `==`** (not `>=`, `<=`, or `!=`). Scalar constants must fit signed `i64`.
- **`?` only wraps function calls** (`foo()?` / `mod.foo()?`), not variables (`m?`), and cannot mix `Option<T>` with `Result<T, E>`.
- **Avoid passing inline sub-slices (`buf[a..b]`) directly into arbitrary expressions** (use named `sl = buf[a..b]` bindings where supported).
- **Stage 2 `stratac` is a subset native compiler:** prefer `./strata` for full v0.7 feature parity; when invoking `stratac` directly, pass `--windows` (not `--win`) and put flags before `<input.core> <output_bin>`.
