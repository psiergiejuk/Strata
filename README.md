# STRATA

**STRATA** is a layered native programming system uniting a single hardware-aligned memory foundation with progressive lowering from concise high-level logic down to raw x86-64 silicon—with **zero `libc` dependency** and zero internal FFI.

Instead of a monolithic compiler making a single leap from abstract syntax to machine code, STRATA lowers `.core` programs step-by-step through a canonical 5-layer cascade:

```text
Core 4 (Ergonomics & Tests) → Core 3 (Scoped Arenas) → Core 2 (Portable Anchor) → Core 1 (Structured Assembly) → Core 0 (x86-64 Machine Code) → ELF64
```

👉 **New to STRATA?** Read the [Language Tutorial](docs/TUTORIAL.md), the frozen [Core 2 Memory & Execution Contract](docs/CORE2_CONTRACT.md), the [System Design & Roadmap](docs/ROADMAP.md), or [AGENTS.md](AGENTS.md) for AI coding agents.

## Highlights (v0.6.0)

- **Stage 2 Self-Hosting Compiler (`compiler/stratac.core`) + 100% Zero-Python Toolchain (`tools/`):** a standalone compiler written in 100% pure STRATA (zero `libc`, unconditional W^X) that compiles itself to a **bit-for-bit identical fixed point** (`stratac2 == stratac3`), emits **both Linux ELF64 and Windows PE32+ (`--target windows-x86_64`)**, and supports `core1 fn`, `enum`, `Result<T, E>` + `?`, `struct` (SROA), `defer`, `test`/`assert`/`with mock` (`--test`), `import`, `match`/`case`, `[]u8` slices, `-g` bounds checks, AVX2 SIMD `table.count`/`sum`, hardware atomics, OS threads, SHM IPC, `print("x={x}")`, `--xray`, and `--json`. Paired with pure-STRATA [tools/strata_exec.core](tools/strata_exec.core) (`15 KB`, **50.6× faster** SUEF v1 loader/inspector) and [tools/strata_pack.core](tools/strata_pack.core) (`21 KB`, byte-identical SUEF v1 packer + RFC 4231 HMAC-SHA256 signer/verifier), STRATA builds, packs, signs, and executes universal Linux+Windows binaries with **zero Python**.
- **Native Windows x64 PE32+ & 1-File SUEF v1 Universal Binaries (Linux + Windows):** compile directly from Linux to standalone Windows `.exe` (`--target windows-x86_64`), both targets (`--target all`), or a **single 1-file SUEF v1 Universal Executable** (`--target universal-x86_64`) that runs natively on Windows (outer W^X PE32+) and natively on Linux from RAM via `memfd_create` + `execveat` (zero-Python `/usr/local/bin/strata-exec` installed by `./scripts/install-binfmt.sh`).
- **Zero-Libc Native GUI (`std.ui`) + Headless UI Testing + JSON `ui.dump()`:** arena-backed UI toolkit (`Window`, `VBox`, `HBox`, `Label`, `Button`, `Input` with mid-text cursor/key-repeat, `Checkbox`, `List`, modal `Dialog`) rendering via native Linux **Wayland** (`wl_shm`, zero `libwayland`/GTK/Qt) and native Windows **Win32** (`USER32`/`GDI32 StretchDIBits`) — with built-in headless layout assertions, visual snapshot hashing, and Android-style JSON `ui.dump()`.
- **Zero-Libc Concurrency, Hardware Atomics, Subprocess & Hardened Shared Memory IPC (`std.ipc`):** native OS threads (`thread_spawn` / `thread_join`: Linux `clone`+`futex`, Windows `CreateThread`), lock-free x86-64 hardware atomics (`std.atomic`: `lock xadd`, `lock cmpxchg`, `mfence`), subprocess execution (`process.run` on Linux + Windows), multiprocessing (`process.fork` / `process.wait`), and a 64 B cache-line-padded lock-free Shared Memory Ring Buffer (`std.ipc`: Linux `MAP_SHARED`, Windows `CreateFileMappingA`/`MapViewOfFile`, handle/magic validation, hybrid spin+sleep ~0% idle CPU, `pop_timeout`, and `close` wakeup).
- **Unified STRATA JSON Protocol & Agent-Ready Kit:** [AGENTS.md](AGENTS.md), [skills/strata/SKILL.md](skills/strata/SKILL.md), `./strata features` live JSON manifest, and consistent `--json` output (`schema_version: "1.0"`, `ok`, `command`, stable error codes `E1001`–`E4001`) across `check`, `build`, `test`, `verify`, `mutate`, `bench`, `xray`, `inspect`, `sign`, and `verify-sig`.
- **First-Class Language-Level Mutation Testing (`@mutate` / `@mutate(N)` & `./strata mutate [--json]`):** annotate critical functions with `@mutate(100)` so `./strata test` automatically mutates them in RAM (`memfd_create`) and fails if any mutant survives — or run whole-file mutation analysis via `./strata mutate --json` (0 bytes in production binaries).
- **Zero-Cost `Option<T>`, `Result<T, E>` & `@must_close` Resource Safety:** first-class `enum`, `Option<T>` (`Some`/`None`), `Result<T, E>` lowered to `(rax, rdx)` (0 B heap, 0 `.eh_frame`), `?` propagation, `must_use`, compile-time `@must_close` handle leak prevention (`E2002`), static `[Error Flow Diagnostics]` in `xray`, and chronological Error Return Trace in `-g` debug builds.
- **Optimizer v1.1 (`src/strata/passes/optimizer.py`):** Core 2 Constant Folding/Propagation, Algebraic Simplification, Strength Reduction (`* 2^k → << k`), Dead Code Elimination, Direct & Additive Tail Call Optimization (TCO), plus Core 1 peephole (`CmpImm`, `push/pop` folding, frame-pointer omission, base-case shrink-wrapping) — automatically disabled in `-g` debug builds.
- **Project Workflow (`strata.toml`) & Unified STRATA JSON Protocol:** `strata new` scaffolds a `strata.toml` project; `strata check/test/verify/build/run/clean --json` work with zero file arguments and emit a uniform JSON schema (`schema_version: "1.0"`, `ok`, `command`, stable error codes `E1001`–`E4001`).
- **Unconditional W^X & Effect Contracts:** zero `RWX` code paths in `elf64.py` and `pe64.py`; transitive `@no_alloc`, `@no_io`, `@no_syscall`, and `@pure` contracts checked at `Core 4 → Core 3`.
- **Data-Oriented SoA/SIMD + Zero-Alloc Fusion:** `table sensors[N]` (`@layout(SoA)`/`@layout(AoS)`), 256-bit AVX2 `count`/`sum`, `min`/`max`, and single-pass fused `table.filter(c1 > c2).sum(c3)` with zero temporary allocations.
- **Native Quality Engine, Verification & STRATA Shield:** built-in `test`/`assert`/`with mock`, doctests (`./strata doc`), native `benchmark "..."` (`./strata bench`, 0 B in production), `./strata verify [--json]` (Verification Report), `./strata build --protect` (W^X string obfuscation), and `./strata sign` / `verify-sig` (`HMAC-SHA256`).

## Quickstart

Install the standalone native compiler (`stratac`, Linux `x86_64`, zero dependencies):

```bash
curl -fsSL https://raw.githubusercontent.com/psiergiejuk/Strata/main/install.sh | sh
```

Or run the full toolchain from source (Linux `x86_64`, Python 3.11+):

```bash
# Scaffold a new project with built-in tests
./strata new my_app && ./strata test my_app/main.core

# Run any .core program natively (compiles to ELF64 & executes)
./strata run examples/hello.core
./strata run examples/re_demo.core

# Run native built-in tests with safe compile-time mocking
./strata test examples/testing_demo.core

# Launch interactive source-level debugger (breakpoints, step, print, backtrace)
./strata debug examples/fib.core

# Compile to a standalone ELF64 binary (add -g for .symtab symbols in gdb/readelf)
./strata build -g examples/fib.core -o /tmp/fib && /tmp/fib

# Build & verify Stage 1 self-hosted compiler (bit-for-bit fixed point)
./strata build compiler/stratac.core -o /tmp/stratac0
/tmp/stratac0 compiler/stratac.core /tmp/stratac1
/tmp/stratac1 compiler/stratac.core /tmp/stratac2
sha256sum /tmp/stratac1 /tmp/stratac2

# Inspect all 5 lowering layers + SIMD & Error Flow diagnostics
./strata xray examples/telemetry_engine.core

# Run full Verification Report (W^X, contracts, SIMD, tests, reproducible SHA-256)
./strata verify examples/telemetry_engine.core

# Cross-compile from Linux to a standalone 1.5 KB Windows x64 .exe (zero LLVM/MinGW)
./strata build --target windows-x86_64 examples/hello.core -o /tmp/hello.exe

# Agent-ready JSON manifest & fast checker
./strata features
./strata check --json examples/telemetry_engine.core
```

## Benchmarks (v0.6.0)

Measured on Linux `x86_64` via `python3 benchmarks/run_benchmarks.py` (median of 3 runs, identical results verified across all languages):

### 1. Columnar SoA Table (`10,000,000` rows, `160 MB`)

| Language / Compiler | Median Time | Binary Size | vs STRATA AVX2 |
|---|---:|---:|---:|
| **STRATA (AVX2 SIMD)** | **75.5 ms** | **391 B** | **1.00x** |
| C (`gcc -O2`) | 67.3 ms | 12.3 KB | 0.89x |
| Rust (`rustc -O`) | 69.8 ms | 9.82 MB | 0.93x |
| STRATA (scalar loop) | 89.4 ms | 399 B | 1.18x |
| C (`gcc -O0`) | 95.3 ms | 12.3 KB | 1.26x |
| Java (OpenJDK) | 135.7 ms | 568 B | 1.80x |
| Node.js (V8) | 212.9 ms | — | 2.82x |
| Python 3.14 | 2827.5 ms | — | 37.46x |

### 2. File I/O (`50,000` writes + `1.6 MB` stream copy)

| Language / Compiler | Median Time | Binary Size | vs STRATA |
|---|---:|---:|---:|
| **STRATA (x86-64 ELF64)** | **16.2 ms** | **557 B** | **1.00x** |
| C (`gcc -O2`) | 17.0 ms | 12.4 KB | 1.05x |
| Rust (`rustc -O`) | 17.5 ms | 9.83 MB | 1.08x |
| Python 3.14 | 45.1 ms | — | 2.79x |
| Java (OpenJDK) | 59.4 ms | 1.6 KB | 3.67x |
| Node.js (V8) | 146.9 ms | — | 9.07x |

### 3. Recursive `fib(35)`

| Language / Compiler | Median Time | Binary Size | vs STRATA |
|---|---:|---:|---:|
| **STRATA (x86-64 ELF64)** | **58.1 ms** | **233 B** | **1.00x** |
| C (`gcc -O2`) | 19.0 ms | 12.1 KB | 0.33x |
| Rust (`rustc -O`) | 27.6 ms | 9.82 MB | 0.47x |
| C (`gcc -O0`) | 68.0 ms | 12.1 KB | 1.17x |
| Java (OpenJDK) | 70.2 ms | 460 B | 1.21x |
| Node.js (V8) | 249.1 ms | — | 4.29x |
| Python 3.14 | 1499.4 ms | — | 25.80x |

### 4. STRATA Performance Suite (`suite/performance/`, Wave 1)

Measured via `python3 suite/run_suite.py` (2 warmups + 7 measured runs, median time, identical checksums verified across all languages; full report in [suite/reports/latest.json](suite/reports/latest.json)):

| Workload | STRATA | C (`gcc -O0`) | C (`gcc -O2`) | Rust (`rustc -O`) | Binary Size (STRATA / C `-O2` / Rust `-O`) |
|---|---:|---:|---:|---:|---:|
| **`sorting`** (200K Heapsort) | **68.55 ms** | 95.71 ms | 31.29 ms | 65.81 ms | **1.3 KB** / 12.6 KB / 10.3 MB |
| **`soa_vs_aos`** (2M rows, AVX2 `SIMD=2`) | **69.55 ms** | 75.90 ms | 48.22 ms | 62.20 ms | **871 B** / 12.7 KB / 10.3 MB |
| **`memory_bw`** (L1/L2/RAM throughput) | **47.01 ms** | 57.05 ms | 18.73 ms | 10.55 ms | **777 B** / 12.6 KB / 10.3 MB |
| **`hash_table`** (open addressing + `Option<i64>`) | **27.20 ms** | 19.58 ms | 13.64 ms | 9.13 ms | **1.2 KB** / 12.7 KB / 10.3 MB |
| **`matmul`** (192×192 tiled 16×16) | **43.35 ms** | 33.37 ms | 12.48 ms | 8.60 ms | **1.6 KB** / 12.7 KB / 10.3 MB |

All 5 workloads pass `@mutate(100)` mutation testing, unconditional W^X, and bit-for-bit reproducible ELF64 verification.

## Testing, STRATA Suite (15 Projects) & Verification

```bash
# Run all 320+ tests (unit, golden, E2E ELF64/PE64/SUEF, W^X, differential, Stage 2 zero-Python toolchain, 15-project Suite)
pytest -q

# Run the Wave 1 Performance Suite against C (-O0/-O2) and Rust (-O) -> suite/reports/latest.json
python3 suite/run_suite.py
```

The `suite/` directory contains **15 standalone `strata.toml` projects** (all `@mutate(100)`, W^X, reproducible SHA-256, CI-verified):
- **Performance (`suite/performance/`):** `matmul` (16×16 cache-tiled), `soa_vs_aos` (AVX2 SIMD), `hash_table` (`Option<i64>`), `sorting` (200K Heapsort, within ~4% of `rustc -O`), `memory_bw` (L1/L2/RAM).
- **Applications & Concurrency (`suite/applications/`, `suite/concurrency/`):** `csv_analytics`, `log_analyzer`, `mini_kv_db` (`@must_close` + `Option<i64>`), `thread_pool` (4 OS threads + `std.atomic`), `ipc_pipeline` (`fork` + `std.ipc`).
- **Platform, Quality, GUI & Agent (`suite/platform/`, `suite/quality/`, `suite/gui/`, `suite/toolchain/`):** `universal_cli` (SUEF v1), `json_fuzz` (200 fuzz cases), `contract_fortress`, `notes_app` (GUI + Headless + `ui.dump()`), `agent_challenge`.

## Editor Support (Vim & VS Code)

- **Vim:** syntax highlighting, `.core` filetype detection, and `:make` integration in `editors/vim/`:
  ```bash
  mkdir -p ~/.vim/pack/local/start
  ln -sf "$(pwd)/editors/vim" ~/.vim/pack/local/start/strata
  ```
- **VS Code:** TextMate grammar and language configuration in `editors/vscode/`:
  ```bash
  ln -sf "$(pwd)/editors/vscode" ~/.vscode/extensions/strata-lang
  ```
