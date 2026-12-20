# STRATA — Agent Instructions

You are working with **STRATA**, a layered native programming system (`Core 4 → Core 3 → Core 2 → Core 1 → Core 0 → Linux x86-64 ELF64`, zero `libc`, `.core` source files).

## Golden Rules (Read First)

1. **Do NOT assume Rust, C, Zig, or Python syntax.** Run `./strata features` first to see the exact JSON manifest of implemented features and available `std.*` modules.
2. **No semicolons (`;`)** — STRATA uses newline-delimited uniform brace syntax (`{ ... }`).
3. **100% explicit memory** — no GC, no implicit `malloc`. Use `table` (SoA/AoS), `buf`, and `defer`.
4. **Never guess whether code compiles** — always verify with `./strata check --json <file.core>`, run tests with `./strata test <file.core>`, and inspect lowering/guarantees with `./strata xray <file.core>`.

## Key Documentation & Verified Examples

- Architectural & memory contract: [docs/CORE2_CONTRACT.md](docs/CORE2_CONTRACT.md)
- Language tutorial: [docs/TUTORIAL.md](docs/TUTORIAL.md)
- Procedural agent skill: [skills/strata/SKILL.md](skills/strata/SKILL.md)
- Verified runnable examples (all CI-checked): `examples/` (start with `examples/telemetry_engine.core`, `examples/testing_demo.core`, `examples/http_server.core`)

## Standard Agent Workflow

1. Run `./strata features` to check supported features and `std.*` modules.
2. Write or edit `.core` code using verified patterns from `skills/strata/SKILL.md` and `examples/`.
3. Validate fast with `./strata check --json <file.core>` and fix any JSON-reported diagnostics.
4. Run native tests (`test "..." { ... }`) via `./strata test <file.core>`.
5. Run `./strata run <file.core>` (or `./strata build -g <file.core> -o app` for bounds checks + Error Return Trace).
6. Use `./strata xray <file.core>` to verify AVX2 SIMD vectorization and zero-cost `Result` Error Flow.
