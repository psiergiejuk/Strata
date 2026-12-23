<p align="center">
  <img src="docs/assets/logo.png" alt="STRATA Logo" width="180" />
</p>

<h1 align="center">STRATA</h1>

<p align="center">
  <strong>Layered native programming system:</strong> <code>Core 4 → Core 0</code> → Linux ELF64 · Windows PE32+ · 1-File Linux + Windows <code>x86_64</code> SUEF v1 Binaries.<br/>
  Zero <code>libc</code> · Zero GC · Zero VM · Zero internal FFI.
</p>

<p align="center">
  <a href="docs/GETTING_STARTED.md">Getting Started</a> ·
  <a href="docs/TUTORIAL.md">Tutorial</a> ·
  <a href="docs/LANGUAGE_REFERENCE.md">Language Reference</a> ·
  <a href="docs/STDLIB_REFERENCE.md">Stdlib (58)</a> ·
  <a href="docs/GAME_TUTORIAL.md">2D Game Tutorial</a> ·
  <a href="docs/COMPATIBILITY.md">Compatibility</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/PACKAGES.md">Packages</a> ·
  <a href="docs/ANDROID_VULKAN.md">Android Vulkan</a> ·
  <a href="docs/CODE_REVIEW.md">Code Review</a> ·
  <a href="docs/ROADMAP.md">Roadmap</a> ·
  <a href="AGENTS.md">AI Agents</a>
</p>

---

## Golden Rules

- **Zero `libc`, zero GC, zero VM** — direct Linux/Windows syscalls and 100% explicit memory (`table`, `buf`, `std.arena`, `scope`, `defer`, `@must_close`).
- **One layered compiler (`Core 4 → Core 0`)** — progressive lowering with no FFI boundary; write high-level logic and drop to `core1` assembly in the same `.core` file.
- **Hardware-first data, SIMD & errors** — columnar `SoA` + runtime-dispatched AVX2/AVX-512 SIMD (with scalar fallback), opt-in `--vulkan` SPIR-V 1.3 compute, zero-cost `Option<T>` / `Result<T, E>` in `(rax, rdx)`, unconditional W^X.
- **Quality is part of the language** — built-in `test`, `with mock`, `@mutate(100)`, `fuzz`, `benchmark`, static `--stack-budget` / `--emit-seccomp`, and Headless GUI testing (`ui.dump()`) — **0 bytes** in production binaries.
- **Linux + Windows `x86_64` from one source** — emit Linux ELF64, Windows PE32+, or a **1-file SUEF v1 binary** (native PE32+ on Windows, `binfmt_misc` loader `strata-exec` on Linux).
- **Agent-native by design** — unified JSON Protocol (`--json`, `schema_version: "1.0"`), `./strata features`, and bit-for-bit reproducible builds.

---

## Benchmarks

Default `gcc -O2` and `rustc -O` target baseline `x86_64` (SSE2), whereas STRATA emits runtime-dispatched **AVX2** for SoA queries. Both tables therefore include **`gcc -O3 -march=native`** and **`rustc -C opt-level=3 -C target-cpu=native`** for symmetric AVX2 comparison.

### 1. STRATA Performance Suite (`suite/performance/`, Wave 1)

Measured on Linux `x86_64` (Intel Xeon AVX2) via `PYTHONPATH=src python3 suite/run_suite.py` (2 warmups + 7 measured runs, median wall time, identical checksums verified across all compilers; `gcc 14.2.0`, `rustc 1.85.1 -C strip=symbols`; C and Rust dynamically link `libc`, while STRATA emits static zero-`libc` ELF64; full report in [suite/reports/latest.json](suite/reports/latest.json)):

| Workload | STRATA | C (`-O0`) | C (`-O2`) | C (`-O3 -march=native`) | Rust (`-O`) | Rust (`opt=3 native`) | Size (STRATA / C `-O2` / Rust) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`hash_table`** (open addressing + `Option<i64>`) | **5.43 ms** | 7.73 ms | 5.23 ms | 5.14 ms | 4.20 ms | 4.53 ms | **957 B** / 15.7 KB / 382.5 KB |
| **`soa_vs_aos`** (2M rows, AVX2 `SIMD=2`) | **36.64 ms** | 41.75 ms | 37.07 ms | 34.45 ms | 36.67 ms | 36.03 ms | **1,065 B** / 15.7 KB / 386.5 KB |
| **`memory_bw`** (L1/L2/RAM throughput) | **9.01 ms** | 26.36 ms | 7.91 ms | 7.42 ms | 5.74 ms | 5.82 ms | **679 B** / 15.6 KB / 382.5 KB |
| **`sorting`** (200K Heapsort) | **25.70 ms** | 51.15 ms | 15.50 ms | 23.29 ms | 26.47 ms | 26.37 ms | **1,019 B** / 15.6 KB / 386.5 KB |
| **`matmul`** (192×192 tiled 16×16) | **10.80 ms** | 19.61 ms | 6.03 ms | 2.65 ms | 3.90 ms | 23.10 ms | **1,370 B** / 15.7 KB / 386.5 KB |

All 5 workloads pass `@mutate(100)` mutation testing, unconditional W^X, and bit-for-bit reproducible ELF64 verification.

### 2. Core Micro-Benchmarks (`benchmarks/run_benchmarks.py`)

STRATA, C, and Rust measured on the same Linux `x86_64` host (2 warmups + 7 runs, median, `gcc 14.2.0`, `rustc 1.85.1`). Java, Node.js, and Python 3.13 reference figures are retained from the earlier baseline run:

| Benchmark | STRATA | C (`-O2`) | C (`-O3 -march=native`) | Rust (`-O`) | Rust (`opt=3 native`) | Java 21 | Node 20 | Python 3.13 | STRATA Size |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **SoA Table** (`10M` rows, AVX2) | **87.7 ms** | 83.1 ms | 87.6 ms | 81.2 ms | 87.5 ms | 193.4 ms | 149.0 ms | 2896.1 ms | **509 B** |
| **File I/O** (`50K` writes + `1.6 MB` copy) | **17.4 ms** | 18.2 ms | 18.7 ms | 20.1 ms | 20.4 ms | 74.9 ms | 66.6 ms | 44.7 ms | **615 B** |
| **Recursive `fib(35)`** | **19.2 ms** | 19.9 ms | 19.3 ms | 28.0 ms | 27.4 ms | 91.2 ms | 121.1 ms | 1313.9 ms | **535 B** |

### 3. Tensor, Autograd & Opt-In Vulkan Compute (`examples/tensor_bench.core`, `examples/vulkan_bench.core`)

Measured on Linux `x86_64` (15 W **Intel Core i5-8265U**, `avx2_fma=1, avx512=0` + **Intel UHD Graphics 620** via Mesa ANV; `./strata run examples/tensor_bench.core` & `./strata run --vulkan examples/vulkan_bench.core`):

| Workload | STRATA CPU (`f64` AVX2+FMA) | STRATA CPU (`f32` AVX2+FMA) | STRATA GPU (`f32` Vulkan + SPIR-V 1.3) | Notes |
|---|---:|---:|---:|---|
| **GEMM `128×128×128`** (2T) | **22.53 GFLOP/s** | **38.21–45.54 GFLOP/s** | **3.92 GFLOP/s** | 1T `f32`: 45.54 GFLOP/s |
| **GEMM `256×256×256`** (2T) | **32.27 GFLOP/s** | **76.94 GFLOP/s** | **6.11 GFLOP/s** | GPU includes per-call host staging |
| **GEMM `512×512×512`** (2T) | **20.94 GFLOP/s** | **83.01 GFLOP/s** | **20.62 GFLOP/s** | 16×16 shared-mem SPIR-V tile |
| **GEMM `1024×1024×1024`** (2T) | **19.71 GFLOP/s** | **81.13 GFLOP/s** | **16.78 GFLOP/s** | `2048×2048` CPU `f32`: **80.94 GFLOP/s** |
| **DOT `1M × 20`** | **23.6 ms** | **10.5 ms** | — | ~15 GB/s RAM bandwidth |
| **MLP `32→64→10` (`batch=32`, 500 steps + autograd)** | **78.1 ms** | **28.3 ms** | — | ~57 µs/step (`f32`), zero GC |
| **Conv2D `4×16×32×32→32 k3` (`×5`)** | — | **21.3 ms** | — | ~4.2 ms/batch (im2col + GEMM) |
| **Pre-LN Transformer `S=128 D=256 H=8` (`×10`)** | — | **60.2 ms** | — | ~6.0 ms/block (causal MHA + GELU) |

*(Default builds remain 100% static and `PT_INTERP`-free; pass `--vulkan` to opt into dynamic `libvulkan.so.1` compute dispatch.)*

---

## Quickstart

```bash
# Bootstrap the zero-Python native toolchain (9 core binaries + 2 adapters: strata-lsp, strata-mcp)
make bootstrap

# Run programs, built-in tests, or the native W^X REPL
./strata run examples/hello.core
./strata test --all
make repl
```

---

## Explore STRATA (Docs & Hints)

| Topic | Hint | Link |
| --- | --- | --- |
| **Getting Started** | Prerequisites, `make bootstrap`, first program, `strata.toml`, REPL v3, cross-compile `--icon`, troubleshooting | [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) |
| **Language Reference** | Grammar, types, nominal handles, `match`, `Result`/`Option`/`?`, `scope`/`defer`, UFCS, effects, static compiler limits & CLI flags | [docs/LANGUAGE_REFERENCE.md](docs/LANGUAGE_REFERENCE.md) |
| **Standard Library Reference** | Complete API index for all **58** `std.*` modules (`28,125` lines) incl. `game`, `physics2d`, `particles`, `tween`, `audio`, `image`, `png`, `vec`, `spirv` | [docs/STDLIB_REFERENCE.md](docs/STDLIB_REFERENCE.md) |
| **2D Game Tutorial** | Zero-libc `@no_alloc` platformer guide (`std.game`, `std.physics2d`, `std.particles`, `std.tween`, `std.gfx`, `std.spirv` 64 B GPU instancing) | [docs/GAME_TUTORIAL.md](docs/GAME_TUTORIAL.md) |
| **Tools & Observability** | `test`, `log`, `dev`, `xray`, `ir`, `verify`, `fuzz`, `mutate`, `debug`, `doc`, `repl`, structured diagnostics (`E1001`–`E2008`), **`strata-lsp` & `strata-mcp` adapters** | [docs/TOOLS_REFERENCE.md](docs/TOOLS_REFERENCE.md) |
| **Compatibility Matrix** | Targets (`linux-x86_64`, `windows-x86_64`, `universal-x86_64`, `linux-arm64`, `android-arm64`, `esp32-c3`), features, all **58** stdlib modules, verification honesty & stability | [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) |
| **Architecture & Toolchain** | 5-layer lowering (`Core 4 → Core 0`), 16-file compiler map, 9 core binaries + 2 adapters (`strata-lsp`, `strata-mcp`), PE32+ `.rsrc`, `STRACAP`, REPL v3, Golden Rules G1–G8 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| **Language Tutorial** | 30-chapter step-by-step guide from `hello.core` to `std.net` v2, `.spkg`, `--icon`, seccomp, `std.tensor`, `--vulkan` & REPL v3 | [docs/TUTORIAL.md](docs/TUTORIAL.md) |
| **Packages & Registry** | Pure-STRATA `.spkg` package manager (`strata-pkg`), SemVer 2.0.0 ranges, transitive resolution, HMAC-SHA256 index signing & cache | [docs/PACKAGES.md](docs/PACKAGES.md) |
| **Core 4 & Core 5 Ergonomics** | Explicit arenas, `scope a { ... }`, nominal handles (`type Name = i64`), `for ... in`, static UFCS, top-level `?` vs Python/Java/Rust | [docs/CORE4_CORE5.md](docs/CORE4_CORE5.md) |
| **Memory & Layer Contract** | Formal `Core 2` portable anchor, W^X invariants, and effect system (`@pure`, `@no_alloc`, `@no_io`, `@no_syscall`) | [docs/CORE2_CONTRACT.md](docs/CORE2_CONTRACT.md) |
| **AI Agents & JSON Protocol** | `./strata features`, `--json` schema, verified syntax rules, and procedural agent skill | [AGENTS.md](AGENTS.md) · [SKILL.md](skills/strata/SKILL.md) |
| **Runnable Examples & Suite** | Verified `.core` demos (`core4/5_demo`, `tensor_bench`, `vulkan_bench`, `ui_notes_app`, `ipc_demo`) and 15-project benchmark/quality suite | [examples/](examples/) · [suite/](suite/) |
| **Android & Vulkan SDF UI (`arm64-v8a`)** | Static `android-arm64` Termux/CLI guide plus zero-Kotlin/NDK/GLSL `NativeActivity` CPU + Vulkan 1.1 / SPIR-V 1.3 SDF + `ADRP+ADD` PIC + CI | [docs/ANDROID.md](docs/ANDROID.md) · [docs/ANDROID_VULKAN.md](docs/ANDROID_VULKAN.md) |
| **Code Review & Debt Audit** | P0/P1 bug hunt (incl. `ANativeActivityCallbacks` ABI fix), G5 anti-monster & duplication tables, G7 headroom, honest verification matrix | [docs/CODE_REVIEW.md](docs/CODE_REVIEW.md) |
| **ESP32-C3 Bare-Metal (RV32IM)** | Zero-C native `esp32-c3` `0xE9` firmware image (`chip_id=5`, WDT disable, UART0, GPIO, MMIO), honest boundaries & Android audit | [docs/ESP32.md](docs/ESP32.md) |
| **Roadmap & History** | Completed milestones, open items, and round-by-round changelog | [docs/ROADMAP.md](docs/ROADMAP.md) · [CHANGELOG.md](CHANGELOG.md) |
