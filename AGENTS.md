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
  - Lock-Free Shared Memory IPC (`std.ipc`, `pop_timeout`, `fork` + threads): `examples/ipc_demo.core`
  - Zero-libc HTTP server: `examples/http_server.core`
  - Zero-Python Native Toolchain: `compiler/stratac.core` (Stage 2 self-hosted compiler: Linux ELF64 + Windows PE32+), `tools/strata_exec.core` (15 KB SUEF v1 loader/inspector), `tools/strata_pack.core` (21 KB SUEF v1 packer + HMAC-SHA256 signer/verifier)

## Standard Agent Workflow

1. Run `./strata features` to check supported features, targets, and `std.*` modules.
2. Write or edit `.core` code using verified patterns from `skills/strata/SKILL.md` and `examples/`.
3. Validate fast with `./strata check --json <file.core>` and fix any JSON-reported diagnostics.
4. Run native tests (`test "..." { ... }`) and language-level `@mutate` / `@mutate(N)` contracts via `./strata test <file.core>`.
5. Run whole-file mutation testing with `./strata mutate --json <file.core>`.
6. Run `./strata verify --json <file.core>` (W^X, effect contracts, reproducible SHA-256, tests).
7. Build single-target or 1-file universal Linux+Windows executables:
   - Linux ELF64: `./strata build <file.core> -o app`
   - Windows PE32+: `./strata build --target windows-x86_64 <file.core> -o app.exe`
   - 1-file SUEF v1 Universal Binary: `./strata build --target universal-x86_64 <file.core> -o app.exe` (`./strata inspect app.exe`, `./strata exec app.exe`).
8. Use `./strata xray <file.core>` to verify AVX2 SIMD vectorization and zero-cost `Result` Error Flow.
