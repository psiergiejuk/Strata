<p align="center">
  <img src="docs/assets/logo.png" alt="STRATA Logo" width="180" />
</p>

<h1 align="center">STRATA</h1>

<p align="center">
  <strong>Layered native programming system:</strong> <code>Core 0..8</code> strict onion (native <code>stratac</code> <code>Core 8 → Core 5 → Core 0</code> + standalone <code>strata-c67</code> <code>Core 7 → Core 6 → Core 5</code>) → Linux ELF64 · Windows PE32+ · 1-File Linux + Windows <code>x86_64</code> SUEF v1 Binaries.<br/>
  Zero <code>libc</code> · Zero GC in <code>Core 0–5</code> (no tracing GC at any level: <code>Core 6</code> arena + <code>deinit</code>, <code>Core 7</code> slab ARC/Perceus) · Zero VM · Zero internal FFI.
</p>

<p align="center">
  <strong>v0.9.110</strong> (2026-12-29) · <strong>117</strong> Core 8 blocks · <strong>71</strong> <code>std.*</code> modules · <code>119</code> test files / <code>413</code> tests · Windows PE32+ + Linux ELF64
</p>

<p align="center">
  <a href="docs/GETTING_STARTED.md">Getting Started</a> ·
  <a href="docs/TUTORIAL.md">Tutorial</a> ·
  <a href="docs/LANGUAGE_REFERENCE.md">Language Reference</a> ·
  <a href="docs/STDLIB_REFERENCE.md">Stdlib (71)</a> ·
  <a href="docs/GAME_TUTORIAL.md">2D Game Tutorial</a> ·
  <a href="docs/COMPATIBILITY.md">Compatibility</a> ·
  <a href="docs/ERRORS.md">Error Codes</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/PACKAGES.md">Packages</a> ·
  <a href="docs/ANDROID_VULKAN.md">Android Vulkan</a> ·
  <a href="docs/CODE_REVIEW.md">Code Review</a> ·
  <a href="docs/ROADMAP.md">Roadmap</a> ·
  <a href="AGENTS.md">AI Agents</a>
</p>

---

## Golden Rules

- **Zero `libc`, zero tracing GC, zero VM** — direct Linux/Windows syscalls with no GC by design across layers:
  - **`Core 0–5` (no GC, no ARC):** 100% explicit memory (`table`, `buf`, `std.arena`, `scope`, `defer`, `@must_close`).
  - **`Core 6` (no GC, no hidden ARC):** OOP on explicit arena with deterministic `deinit` and zero-`mfence` bump (`strata-c67` lowering + `exp/core67/*`).
  - **`Core 7` (no tracing GC / no STW):** deterministic slab ARC + Perceus reuse-in-place, `weak`, `@shared`, `borrow`, `@no_rc`, CoW, SSO, and `fused` pipelines (`strata-c67` lowering + `exp/core67/*`).
- **One layered compiler (`Core 0 → Core 8` strict onion)** — `stratac` lowers `Core 8 → Core 5 → Core 0` (`<= 656K` G7 budget; `block`/`@rate`/`|>` are checked and lowered here, `E8020`–`E8024`), while `strata-c67` lowers `Core 7 → Core 6 → Core 5` cleanly with zero FFI boundary; write high-level logic and drop to `core1` assembly in the same `.core` file.
- **Memory honesty, not luck** — literals and `const [..]` live in `RX` `.rodata`, so writing through one is `E8030` at compile time (was a bare SIGSEGV); `E8030` follows wrappers and `"{...}"` interpolation, and the slice-variable-from-literal gap is documented, not glossed over.
- **Hardware-first data, SIMD & errors** — columnar `SoA` + runtime-dispatched AVX2/AVX-512 SIMD (with scalar fallback), opt-in `--vulkan` SPIR-V 1.3 compute, zero-cost `Option<T>` / `Result<T, E>` in `(rax, rdx)`, unconditional W^X.
- **Quality is part of the language** — built-in `test`, `with mock`, `@mutate(100)`, `fuzz`, `benchmark`, static `--stack-budget` / `--emit-seccomp`, and Headless GUI testing (`ui.dump()`) — **0 bytes** in production binaries.
- **Linux + Windows `x86_64` from one source** — emit Linux ELF64, Windows PE32+, or a **1-file SUEF v1 binary** (native PE32+ on Windows, `binfmt_misc` loader `strata-exec` on Linux).
- **Pipelines are the composition primitive (`Core 8` / Level 8)** — a `block` is an ordinary `fn` with a mandatory `@rate(in:, out:)`; `a |> f` is a call plus implicit propagation of the `Outcome` tag, so `E8020` (producer class vs. consumer class) is proven **statically** and there is no runtime, no queue and no allocation behind a pipeline. `std.blocks` ships **117** blocks (100 starter blocks + 8 handle variants + 9 service blocks) and `examples/level8/` has **14** runnable pipelines.
- **Agent-native by design** — unified JSON Protocol (`--json`, `schema_version: "1.0"`), `./strata features`, and bit-for-bit reproducible builds.

---

## Benchmarks

Benchmarks are split cleanly by layer so memory-model tradeoffs stay explicit:
- **Part A — `STRATA Core 0–4`** *(native `0.9.110`, zero GC, zero ARC — static/arena; plus `Core 5` Tensor/Vulkan/CUDA)*
- **Part B — `STRATA Core 6` & `Core 7`** *(prototype `exp/core67/*` — `Core 6`: zero-GC OOP on arena + `deinit`; `Core 7`: slab ARC/Perceus, zero tracing GC/STW)*

---

### Part A — `STRATA Core 0–4` (Zero GC, Zero ARC; Native `0.9.110`)

#### A0. Real-World End-to-End Benchmark Suite (`benchmarks/real/`, Logged History in `benchmark_log.jsonl`)

8 realistic CPU & GPU workloads with deterministic checksums, append-only performance history ([benchmark_log.jsonl](benchmark_log.jsonl)), zero-Python runner & CI regression gate ([scripts/bench_real.sh](scripts/bench_real.sh), `--check`, `--import`), and head-to-head external harness ([benchmarks/real/compare_external.py](benchmarks/real/compare_external.py)).

Measured on Linux `x86_64` (**Intel Core i5-8265U 4C/8T** + **Intel UHD Graphics 620** Vulkan; `gcc`, `rustc -O`, `go`, PyTorch, `llama.cpp`, TensorFlow; lower ms is better):

| # | Workload | **STRATA** | Rust `-O` | C `-O2` | C `-O3` | Go | PyTorch | `llama.cpp` | TensorFlow | STRATA Result |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | **[cpu_csv_etl](benchmarks/real/cpu_csv_etl.core)** (`200K` CSV rows ETL) | **10.04 ms** | 10.22 ms | 10.75 ms | 7.64 ms | 10.55 ms | — | — | — | **Faster than Rust `-O`, Go & C `-O2`** (`513 MB/s`) |
| 2 | **[cpu_kv_engine](benchmarks/real/cpu_kv_engine.core)** (`300K` KV ops, 64K table) | **8.26 ms** | 7.02 ms | 7.19 ms | 5.66 ms | 16.34 ms | — | — | — | **`~2×` faster than Go**, `85%` of Rust |
| 3 | **[cpu_json_stream](benchmarks/real/cpu_json_stream.core)** (`50K` NDJSON stream) | **4.78 ms** | 5.28 ms | 5.48 ms | 6.04 ms | 10.28 ms | — | — | — | **`#1` — beats Rust, C `-O2`/`-O3` & Go** (`651 MB/s`) |
| 4 | **[cpu_transformer_block](benchmarks/real/cpu_transformer_block.core)** (`S=128 D=256 H=8` 4T) | **1.44 ms** | — | — | — | — | 3.42 ms | — | 5.31 ms | **`#1` — `2.38×` vs PyTorch oneDNN, `3.69×` vs TF!** |
| 5 | **[gpu_transformer_prefill](benchmarks/real/gpu_transformer_prefill.core)** (`S=256 D=512 FFN=2048`) | **7.99 ms** | — | — | — | — | 8.07 ms | 9.28 ms | 10.68 ms | **`#1` — beats PyTorch, `llama.cpp` & TF** |
| 6 | **[gpu_llm_decode](benchmarks/real/gpu_llm_decode.core)** (`M=8 D=1024 FFN=2048`) | **1.06 ms** | — | — | — | — | 1.49 ms | 0.96 ms | 2.51 ms | **`+41%` vs PyTorch, `2.37×` vs TF** (`7,554 tok/s`) |
| 7 | **[gpu_mlp_train](benchmarks/real/gpu_mlp_train.core)** (`100` SGD steps in VRAM) | **43.17 ms** | — | — | — | — | 55.65 ms | — | 79.12 ms | **`#1` — `+29%` vs PyTorch, `+83%` vs TF** |
| 8 | **[gpu_sho_ingest](benchmarks/real/gpu_sho_ingest.core)** (`8×512²` CPU norm+GPU) | **19.14 ms** | — | — | — | — | 15.06 ms | 17.18 ms | 25.90 ms | **`+35%` vs TF** (`3.20×` speedup via `std.sho`) |

**Kaggle Xeon + NVIDIA Tesla T4 (`--cuda` pure-STRATA PTX 7.0 JIT vs C, PyTorch `2.11+cu130`, TensorFlow `2.21` — imported into [benchmark_log.jsonl](benchmark_log.jsonl)):**

| # | Workload | **STRATA (`--cuda` / CPU 4T)** | C `-O2` | C `-O3` | PyTorch (`cu130`) | TensorFlow (`2.21`) | STRATA Result on Tesla T4 |
|---|---|---:|---:|---:|---:|---:|---|
| 1 | **`cpu_csv_etl`** (`200K` CSV rows) | **6.24 ms** (`826 MB/s`) | 7.11 ms | 6.37 ms | — | — | **Beats C `-O2` & ties C `-O3`!** |
| 2 | **`cpu_kv_engine`** (`300K` KV ops) | **5.29 ms** (`56.7M ops/s`) | 4.32 ms | 4.42 ms | — | — | `82%` of C `-O2` |
| 3 | **`cpu_json_stream`** (`50K` NDJSON) | **2.96 ms** (`1,051 MB/s`) | 2.98 ms | 3.29 ms | — | — | **`#1` — >1 GB/s, beats C `-O2` & C `-O3`!** |
| 4 | **`cpu_transformer_block`** (`S=128 D=256`) | **2.31 ms** (`55.5k tok/s`) | — | — | 2.56 ms | 5.61 ms | **`#1` — beats PyTorch oneDNN & `2.43×` vs TF!** |
| 5 | **`gpu_transformer_prefill`** (`S=256 D=512`) | **0.65 ms** (`396.3k tok/s`) | — | — | 0.53 ms | 1.75 ms | **`2.71×` vs TensorFlow**, `82%` cuBLAS |
| 6 | **`gpu_llm_decode`** (`M=8 D=1024`) | **0.24–0.26 ms** (`33.8k tok/s`) | — | — | 0.15–0.19 ms | 0.71 ms | **`2.73×` vs TensorFlow**, 8-row Split-K PTX |
| 7 | **`gpu_mlp_train`** (`100` SGD steps) | **22.31 ms** (`4,481 steps/s`) | — | — | 181.29 ms | 51.90 ms | **`#1` — `8.1×` faster than PyTorch, `2.33×` vs TF!** |
| 8 | **`gpu_sho_ingest`** (`8×512²` Dual-Stream) | **10.90 ms** (`723 b/s`) | — | — | 11.20 ms | 9.24 ms *(GPU norm)* | **Beats PyTorch CUDA!** |

Reproduce or check for regressions: `./scripts/bench_real.sh` · `./scripts/bench_real.sh --check` · remote/Kaggle import: `./scripts/bench_real.sh --print-jsonl > t4.jsonl` → `./scripts/bench_real.sh --import t4.jsonl`.

Default `gcc -O2` and `rustc -O` target baseline `x86_64` (SSE2), whereas STRATA emits runtime-dispatched **AVX2** for SoA queries. Both tables therefore include **`gcc -O3 -march=native`** and **`rustc -C opt-level=3 -C target-cpu=native`** for symmetric AVX2 comparison.

#### A1. STRATA Performance Suite (`suite/performance/`, Wave 1 — `Core 3–4`)

Measured on Linux `x86_64` (`Intel Core i5-8265U` AVX2) via `python3 suite/run_suite.py` (2 warmups + 7 measured runs, median wall time, identical checksums verified across all compilers; `gcc 16.2.1`, `rustc 1.100.0 -C strip=symbols`; C and Rust dynamically link `libc`, while STRATA emits static zero-`libc` ELF64; full report in [suite/reports/latest.json](suite/reports/latest.json)). Detected layers: `hash_table` = **`Core 4`**, other 4 = **`Core 3`**.

| Workload | Sources | STRATA (`Core 3–4`) | C (`-O0`) | C (`-O2`) | C (`-O3 -march=native`) | Rust (`-O`) | Rust (`opt=3 native`) | STRATA Size |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`soa_vs_aos`** (`Core 3`, 2M rows, AVX2 `SIMD=2`) | [main.core](suite/performance/soa_vs_aos/main.core) · [ref.c](suite/performance/soa_vs_aos/ref.c) · [ref.rs](suite/performance/soa_vs_aos/ref.rs) | **48.91 ms** | 65.62 ms | 51.70 ms | 50.32 ms | 52.11 ms | 52.10 ms | **1,248 B** |
| **`memory_bw`** (`Core 3`, L1/L2/RAM, AVX2 `SIMD=1`) | [main.core](suite/performance/memory_bw/main.core) · [ref.c](suite/performance/memory_bw/ref.c) · [ref.rs](suite/performance/memory_bw/ref.rs) | **10.83 ms** | 51.31 ms | 15.13 ms | 13.22 ms | 12.23 ms | 10.37 ms | **1,440 B** |
| **`matmul`** (`Core 3`, 192×192 tiled, AVX2 `SIMD=1`) | [main.core](suite/performance/matmul/main.core) · [ref.c](suite/performance/matmul/ref.c) · [ref.rs](suite/performance/matmul/ref.rs) | **8.77 ms** | 34.88 ms | 10.95 ms | 5.43 ms | 9.26 ms | 34.12 ms | **2,336 B** |
| **`sorting`** (`Core 3`, 200K Heapsort) | [main.core](suite/performance/sorting/main.core) · [ref.c](suite/performance/sorting/ref.c) · [ref.rs](suite/performance/sorting/ref.rs) | **62.79 ms** | 90.48 ms | 39.76 ms | 52.48 ms | 56.81 ms | 58.39 ms | **1,632 B** |
| **`hash_table`** (`Core 4`, open addressing + `Option<i64>`) | [main.core](suite/performance/hash_table/main.core) · [ref.c](suite/performance/hash_table/ref.c) · [ref.rs](suite/performance/hash_table/ref.rs) | **11.33 ms** | 16.71 ms | 10.02 ms | 10.00 ms | 9.19 ms | 9.37 ms | **1,440 B** |

All 5 workloads pass `@mutate(100)` mutation testing, unconditional W^X, and bit-for-bit reproducible ELF64 verification.

#### A2. Core Micro-Benchmarks (`benchmarks/run_benchmarks.py` — `Core 2`)

Measured on the same Linux `x86_64` host (`gcc 16.2.1`, `rustc 1.100.0`, OpenJDK, Node.js, Python 3.14; 3-run medians, identical exit codes verified across all languages):

| Benchmark | Sources | STRATA (`Core 2`) | C (`-O2`) | C (`-O3 -march=native`) | Rust (`-O`) | Rust (`opt=3 native`) | Java (OpenJDK) | Node.js (V8) | Python 3.14 | STRATA Size |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **SoA Table** (`10M` rows, 160 MB) | [soa_table.core](benchmarks/soa_table.core) · [soa_table.c](benchmarks/soa_table.c) · [soa_table.rs](benchmarks/soa_table.rs) | **134.5 ms** | 136.5 ms | 120.7 ms | 129.1 ms | 120.6 ms | 252.2 ms | 417.6 ms | 5964.6 ms | **544 B** |
| **File I/O** (`50K` writes + `1.6 MB` copy) | [file_io.core](benchmarks/file_io.core) · [file_io.c](benchmarks/file_io.c) · [file_io.rs](benchmarks/file_io.rs) | **30.6 ms** | 32.9 ms | 32.3 ms | 34.5 ms | 33.8 ms | 141.3 ms | 295.8 ms | 92.5 ms | **900 B** |
| **Recursive `fib(35)`** | [fib35.core](benchmarks/fib35.core) · [fib35.c](benchmarks/fib35.c) · [fib35.rs](benchmarks/fib35.rs) | **103.3 ms** | 35.1 ms | 37.7 ms | 50.3 ms | 52.9 ms | 137.6 ms | 485.7 ms | 2678.4 ms | **520 B** |

#### A2b. Core 0–8 Layer Comparison (Memory, Cost & Verified Runnable Files)

Every STRATA layer compiles down to the same zero-`libc` W^X native binary; higher layers add ergonomics and structure without introducing a tracing GC:

| Layer | Name | Key Features | Memory Model | Typical Overhead vs `Core 2` | Verified Runnable Files |
|---|---|---|---|---|---|
| **`Core 0`** | Raw Substrate | Straight-line arithmetic, `file_write`, `exit` (0 functions/loops/branches) | Immediate / stack (`~500 B` ELF64) | `1.00×` (minimal binary) | [core0_raw.core](examples/levels/core0_raw.core) · [core0_const_exit.core](examples/levels/core0_const_exit.core) |
| **`Core 1`** | Structured Assembly | `core1 fn`, `@arch`, explicit registers (`rdi/rsi/rdx/rcx`), `syscall`, `mfence` | Raw static / stack | `1.00×` (hardware floor) | [core1_asm.core](examples/levels/core1_asm.core) · [core1_mfence_imm.core](examples/levels/core1_mfence_imm.core) |
| **`Core 2`** | Portable Anchor | `fn`, `loop`, `for`, `table` SoA, `buf`, `struct`, `enum` | Static `.bss` / stack (`0` heap) | `1.00×` (`1–2 KB` bin) | [soa_table.core](benchmarks/soa_table.core) · [fib35.core](benchmarks/fib35.core) · [core2_imperative.core](examples/levels/core2_imperative.core) |
| **`Core 3`** | Contracts & Tests | `test`, `assert`, `@mutate(100)`, `@pure`, `@no_alloc`, `defer` | Static `.bss` / stack (`0 B` test cost) | `1.00×` (`0 B` in prod) | [matmul/main.core](suite/performance/matmul/main.core) · [memory_bw/main.core](suite/performance/memory_bw/main.core) · [soa_vs_aos/main.core](suite/performance/soa_vs_aos/main.core) · [sorting/main.core](suite/performance/sorting/main.core) |
| **`Core 4`** | Arenas & Typed Errors | `Option<T>`, `Result<T, E>`, `?`, `std.arena`, `std.list`/`dict` | Explicit arenas (`mmap` + `defer`) | `1.04×` (`table`+`Option`), `1.4×` (`arena.ld64`) | [hash_table/main.core](suite/performance/hash_table/main.core) · [core4_arena.core](examples/levels/core4_arena.core) · [core4_arena_collections.core](examples/levels/core4_arena_collections.core) |
| **`Core 5`** | Ergonomics | `scope`, UFCS, `for-in`, `fmt`, `std.tensor`, `std.ui` | Scoped arenas (`-g` `0xDD` poison) | `1.0×` (0 B when unused) | [ergonomics_demo.core](examples/ergonomics_demo.core) · [tensor_bench.core](examples/tensor_bench.core) · [core5_ergonomics.core](examples/levels/core5_ergonomics.core) |
| **`Core 6`** | Zero-GC OOP | `class`, `value class`, `soa class`, `interface`, `with`, `deinit` | Explicit arena (`alloc_local`, 0 `mfence`) | `1.0–1.1×` (`soa class` / inline setters) | [core6_classes.core](examples/c67/core6_classes.core) · [core6_value_soa.core](examples/c67/core6_value_soa.core) · [core6_oop.core](examples/levels/core6_oop.core) |
| **`Core 7`** | Deterministic ARC | `@shared class`, slab ARC + Perceus reuse, `weak`, `borrow`, `@no_rc`, `fused` | Slab ARC (`0` tracing GC / `0` STW) | `1.0–1.4×` (`@no_rc`/`fused`/Perceus, `~16 KB`) | [core7_packet_fused.core](examples/c67/core7_packet_fused.core) · [core7_shared_arc.core](examples/c67/core7_shared_arc.core) · [core7_perceus_reuse.core](examples/levels/core7_perceus_reuse.core) |
| **`Core 8`** | Dataflow Pipelines | `block`, `@rate(in:, out:)`, `\|>`, `Outcome` (`Ok`/`Buffered`/`Dropped`) | Zero-alloc static pipeline lowering | `1.0×` (lowered directly by `stratac`) | [log_audit_pipeline.core](examples/log_audit_pipeline.core) · [log_rate_budget_demo.core](examples/log_rate_budget_demo.core) |

#### A3. Tensor, Autograd & Opt-In GPU Compute (`--cuda` PTX JIT + `--vulkan` SPIR-V 1.3 — `Core 5`, zero GC / zero ARC)

**1) NVIDIA Tesla T4 GPU (`--cuda` pure-STRATA PTX 7.0 JIT — zero `nvcc`, zero `<cuda.h>`, zero cuBLAS, zero C/C++)** vs **PyTorch 2.11.0+cu130** vs **`llama.cpp` (`ggml` CUDA)** — 100% VRAM-resident, measured on Kaggle Tesla T4 (`SM=40, CC=7.5`, [strata_gpu_bench.core](suite/gpu_bench/strata_gpu_bench.core) · [bench_vs_pytorch_llama.py](suite/gpu_bench/bench_vs_pytorch_llama.py) · [std/cuda.core](std/cuda.core) · [std/tensor_gpu.core](std/tensor_gpu.core)):

**Uczciwość pomiaru (`v0.9.100`):** wiersze poniżej pochodzą z harnessu **przed** poprawkami
pomiaru. Harness od `v0.9.100` raportuje surowe nanosekundy (zamiast dzielenia do µs liczbami
całkowitymi, co ucinało do ~17% na operacjach jednotensowych), używa **tej samej liczby
rozgrzewek po obu stronach** (`warmup=32`, wcześniej STRATA 32 / PyTorch 3), mierzy **oba tryby
alokacji** (`into` vs `alloc`) i liczy oba zestawienia tryb-do-trybu, a na końcu **weryfikuje
wyniki** (GEMM kontra referencja `f64` na CPU, suma wiersza softmaxu = 1). Najbardziej zawyżone
są wiersze z czasem jednocyfrowym w µs (`LayerNorm`, `Softmax`, `Elementwise`): tam obcięcie do
µs, zimny zegar PyTorcha i zapis `into` po stronie STRATY działały w jedną stronę. Liczby
należy traktować jako orientacyjne do ponownego pomiaru przez
`python3 suite/gpu_bench/bench_vs_pytorch_llama.py` na T4.

| Workload (`f32`/`fp16`, 100% VRAM) | **STRATA CUDA** (Pure PTX 7.0) | PyTorch 2.11 (`cuBLAS`) | `llama.cpp` (`cuBLAS`) | STRATA Highlights |
|---|---:|---:|---:|---|
| **`512×512` LayerNorm** | **`0.006 ms`** | `0.020 ms` | `0.019 ms` | **`#1` — `3.33×` vs PyTorch, `3.17×` vs `llama.cpp`** (`v4`+smem + `shfl.sync`) |
| **`512×512` Softmax** | **`0.006 ms`** | `0.012 ms` | `0.044 ms` | **`#1` — `2.00×` vs PyTorch, `7.33×` vs `llama.cpp`** (single-pass `v4`+smem) |
| **`512×512` FP32 GEMM** | **`0.084 ms`** (`3,195.6 GF/s`) | `0.093 ms` (`2,890.4 GF/s`) | `0.167 ms` (`1,611.1 GF/s`) | **`#1` — `1.11×` vs PyTorch cuBLAS, `1.99×` vs `llama.cpp`** (`128×64` double-buffered) |
| **`512×512` Fused GEMM+GELU** | **`0.084 ms`** | `0.113 ms` | `0.166 ms` | **`#1` — `1.35×` vs PyTorch, `1.98×` vs `llama.cpp`** (epilogue fusion) |
| **`512×512` Full FFN Block (4 ops)** | **`0.191 ms`** | `0.217 ms` | `0.366 ms` | **`#1` — `1.14×` vs PyTorch, `1.92×` vs `llama.cpp`**, 0 cuBLAS |
| **`512×512` Elementwise `v4` (`add`)** | **`0.005 ms`** | — | — | `ld.global.nc.v4.f32` + `st.global.v4.f32` (`~629 GB/s` L2) |
| **`512×512` GEMV (`M=1`) / Narrow (`M=8`)** | **`0.005 ms` / `0.016 ms`** | — | — | LLM decode: warp-shuffle `GEMV` (`rowop op 9`) & deterministic `Split-K` |
| **`512×512` Pinned H2D Upload (1 MB)** | **`0.087 ms`** | — | — | `cuMemAllocHost` + `cuMemcpyHtoDAsync` (`~12.0 GB/s` PCIe) |
| **`512×512` FP16 Tensor Core GEMM** | **`0.020 ms`** (`13.42 TFLOP/s`) | `0.031 ms` (`8.73 TFLOP/s`) | — | **`#1` — `1.55×` faster than PyTorch cuBLAS** (`128×64×32` pipelined `ldmatrix.x4` + `st.global.v2.f32`) |
| **`1024×1024` LayerNorm** | **`0.037 ms`** | `0.049 ms` | `0.112 ms` | **`#1` — `1.32×` vs PyTorch, `3.03×` vs `llama.cpp`** |
| **`1024×1024` Softmax** | **`0.036 ms`** | `0.043 ms` | `0.135 ms` | **`#1` — `1.19×` vs PyTorch, `3.75×` vs `llama.cpp`** |
| **`1024×1024` FP32 GEMM** | **`0.521 ms`** (`4,121.8 GF/s`) | `0.596 ms` (`3,603.9 GF/s`) | `0.600 ms` (`3,581.0 GF/s`) | **`#1` — `4.12 TFLOP/s` (`1.14×` vs PyTorch cuBLAS, `1.15×` vs `llama.cpp`)**, `128×128 K=8` + 2D CTA swizzle |
| **`1024×1024` Fused GEMM+GELU** | **`0.523 ms`** | `0.633 ms` | `0.633 ms` | **`#1` — `1.21×` faster than PyTorch & `llama.cpp`** (zero extra VRAM pass) |
| **`1024×1024` Full FFN Block (4 ops)** | **`1.123 ms`** | `1.298 ms` | `1.439 ms` | **`#1` — `1.16×` vs PyTorch, `1.28×` vs `llama.cpp`**, 0 cuBLAS |
| **`1024×1024` Elementwise `v4` (`add`)** | **`0.053 ms`** | — | — | `4× f32/thread` (`~238 GB/s` on 1M floats) |
| **`1024×1024` GEMV (`M=1`) / Narrow (`M=8`)** | **`0.012 ms` / `0.058 ms`** | — | — | LLM decode: **`~349 GB/s`** effective `GEMV` + deterministic `Split-K` |
| **`1024×1024` Pinned H2D Upload (4 MB)** | **`0.342 ms`** | — | — | `cuMemAllocHost` + `cuMemcpyHtoDAsync` (`~12.3 GB/s` PCIe) |
| **`1024×1024` FP16 Tensor Core GEMM** | **`0.131 ms`** (`16.39 TFLOP/s`) | `0.102 ms` (`21.06 TFLOP/s`) | — | **`16.39 TFLOP/s`** pure-STRATA PTX pipelined `ldmatrix` + `mma.sync` (`14/14` GPU tests + determinism PASS) |
| **`datapipe` 4-Slot Dual-Stream (`256²`/`512²`/`1024²`)** | **`2.92×` / `2.53×` / `2.38×`** | — | — | 2 persistent CPU workers + `cu_stream_xfer` PCIe overlap ([datapipe_bench.core](examples/datapipe_bench.core), `max_err=0.0`) |
| **`rcache` GPU Residency Cache (`256²`/`512²`/`1024²`)** | **`1.70×` / `1.83×` / `1.48×`** | — | — | LRU + `in_flight` execution-safety pin, **`76 MB`** PCIe saved ([rcache_bench.core](examples/rcache_bench.core), `max_err=0.0`) |
| **`std.sho` CPU PrepCache + `rcache` (`256²`/`512²`/`1024²`)** | **`6.34×` / `7.06×` / `6.07×`** | — | — | 64B-aligned pinned RAM prep cache + RAM↔VRAM coherence ([sho_bench.core](examples/sho_bench.core), `max_err=0.0`) |
| **`std.sho` Stream Lookahead Prefetch (`512² × 8` unique)** | **`1.95×`** (`8.22 → 4.21 ms/b`) | — | — | 2 persistent CPU workers (`prefetch_submit`), 0 cache hits needed ([sho_bench.core](examples/sho_bench.core), `max_err=0.0`) |

**2) Laptop CPU (`AVX2+FMA`) & Integrated GPU (`--vulkan` SPIR-V 1.3)** — measured on Linux `x86_64` (15 W **Intel Core i5-8265U** + **Intel UHD Graphics 620** via Mesa ANV; [tensor_bench.core](examples/tensor_bench.core) · [vulkan_bench.core](examples/vulkan_bench.core) · [tensor_gpu_suite.core](examples/tensor_gpu_suite.core), `163 KB` static zero-`libc` ELF64):

| Workload | STRATA CPU (`f64` AVX2+FMA) | STRATA CPU (`f32` AVX2+FMA) | STRATA GPU (`f32` Vulkan + SPIR-V 1.3) | Notes |
|---|---:|---:|---:|---|
| **GEMM `128×128×128`** (2T) | **18.18–23.55 GFLOP/s** | **51.82 GFLOP/s** | **21.05 GFLOP/s** *(copy: 8.93)* | GPU-resident batched (`std.tensor_gpu`) |
| **GEMM `256×256×256`** (2T) | **28.99 GFLOP/s** | **76.92 GFLOP/s** | **`361 µs`** *(lazy-flush; `3.55×` speedup)* | `HOST_CACHED` + persistent mapping (`DEVICE_LOCAL` VRAM on dGPU) |
| **GEMM `512×512×512`** (2T / 4T) | **21.71 GFLOP/s** | **92.84 / 147.0 GFLOP/s** | **145.7 GFLOP/s** (`1.842 ms`) | `64×64` (`8×4 vec4`) SPIR-V 1.3; `Fused GEMM+GELU` **`1.796 ms`** (tied PyTorch 4T) |
| **GEMM `1024×1024×1024`** (2T / 4T) | **21.89 GFLOP/s** | **95.18 / 173.56 GFLOP/s** *(up to 16T)* | **158.6 GFLOP/s** (`13.535 ms`) | **`set_threads(1..16)`** (`4T`: `173.56 GF/s`); GPU **`~80%` of UHD 620 peak** |
| **ADD / GELU `1M × 10`** | — | **10.57 ms / 16.24 ms** | **8.15 ms / 4.96 ms** *(batched `vec4`)* | `vec4` SPIR-V 1.3 compute (`GELU` **`3.3×` faster than CPU**) |
| **DOT `1M × 20`** | **19.9 ms** | **8.6 ms** | — | ~10.2 GB/s (`f32`) / ~8.0 GB/s (`f64`) |
| **MLP `32→64→10` (`batch=32`, 500 steps + autograd)** | **51.1 ms** | **20.7 ms** | — | ~41 µs/step (`f32`), zero GC (`Core 0–5`) |
| **Conv2D `4×16×32×32→32 k3` (`×5`)** | — | **6.9 ms** | — | ~1.37 ms/batch (im2col + GEMM) |
| **Pre-LN Transformer `S=128 D=256 H=8` (`×10`)** | — | **35.3 ms** | — | ~3.5 ms/block (causal MHA + GELU) |
| **BF16 / FP16 round-trip (`1M × 10`)** | — | **46.9 ms / 125.8 ms** | — | Packed 64-bit / 32-bit quantize/dequantize |

**3) Head-to-head CPU vs NumPy 2.5.4 (OpenBLAS) & C `gcc -O3 -march=native -ffast-math`** (same host, matched thread counts):

| Workload | STRATA `std.tensor` (`163 KB` static) | NumPy 2.5.4 (OpenBLAS) | C `-O3 -march=native` | STRATA vs NumPy |
|---|---:|---:|---:|---:|
| **GEMM `f32` `64×64` (1T)** | **45.97 GFLOP/s** | 33.35 GFLOP/s | — | **`1.38×` faster** |
| **GEMM `f32` `128×128` (1T)** | **51.74 GFLOP/s** | 45.90 GFLOP/s | 13.83 GFLOP/s | **`1.13×` faster** (`3.7×` vs C) |
| **GEMM `f32` `512×512` (1T / 2T)** | **53.20 / 92.84 GFLOP/s** | 54.66 / 100.61 GFLOP/s | 11.39 GFLOP/s (1T) | **`97%` (1T) / `92%` (2T)** (`4.7×` vs C) |
| **GEMM `f32` `1024×1024` (2T)** | **95.18 GFLOP/s** | 102.24 GFLOP/s | — | **`93%` of OpenBLAS** |
| **GELU `1M × 20`** | **20.5 ms** | 191.8 ms | — | **`9.4×` faster** |
| **LayerNorm `512×768 × 50`** | **12.6 ms** | 116.6 ms | — | **`9.3×` faster** |
| **Softmax causal `512×512 × 50`** | **21.2 ms** | 75.4 ms | — | **`3.6×` faster** |
| **MLP `f32` (`32→64→10`, b=32, 500 steps)** | **20.7 ms** | 44.2 ms | — | **`2.1×` faster** |
| **DOT `f64` / `f32` (`1M × 20`)** | **19.9 ms / 8.6 ms** | 27.6 ms / 9.4 ms | — | **`1.39×` / `1.09×` faster** |

**4) Head-to-head Local ML Stack: STRATA (Vulkan + CPU 4T) vs `llama.cpp` (`ggml` 4T) vs PyTorch 2.16 vs TensorFlow 2.22 vs NumPy 2.5.5** — sequential runs on the same laptop (**Intel Core i5-8265U 4C/8T** + **Intel UHD Graphics 620**, all CPU engines at **4 threads**, `llama.cpp` built with `-O3 -march=native` + `llamafile/sgemm` + OpenMP):

*Table 4a — `512×512 f32` (lower ms is better):*

| Op | **STRATA GPU (Vulkan)** | **STRATA CPU (4T)** | `llama.cpp` (4T) | PyTorch 2.16 (4T) | TensorFlow 2.22 (4T) | NumPy 2.5.5 |
|---|---:|---:|---:|---:|---:|---:|
| **GEMM** | `1.695 ms` (`158.3 GF/s`) | `1.982 ms` (`135.4 GF/s`) | `4.974 ms` (`54.0 GF/s`) | **`1.470 ms` (`182.6 GF/s`)** | `5.965 ms` (`45.0 GF/s`) | `2.926 ms` (`91.7 GF/s`) |
| **GEMM+GELU** | **`1.730 ms`** | `2.090 ms` | `4.223 ms` | `2.044 ms` | `18.854 ms` | — |
| **Softmax** | **`0.195 ms`** | `0.332 ms` | `0.601 ms` | `0.495 ms` | `2.026 ms` | — |
| **LayerNorm** | `0.203 ms` | **`0.164 ms`** | `0.395 ms` | `0.256 ms` | `14.116 ms` | — |
| **Full FFN (4 ops)** | **`3.861 ms`** | `5.391 ms` | `4.996 ms` | `5.306 ms` | `37.965 ms` | — |

*Table 4b — `1024×1024 f32` (lower ms is better):*

| Op | **STRATA GPU (Vulkan)** | **STRATA CPU (4T)** | `llama.cpp` (4T) | PyTorch 2.16 (4T) | TensorFlow 2.22 (4T) | NumPy 2.5.5 |
|---|---:|---:|---:|---:|---:|---:|
| **GEMM** | **`12.960 ms` (`165.7 GF/s`)** | `15.288 ms` (`140.4 GF/s`) | `13.767 ms` (`156.0 GF/s`) | `14.117 ms` (`152.1 GF/s`) | `21.978 ms` (`97.7 GF/s`) | `17.996 ms` (`119.3 GF/s`) |
| **GEMM+GELU** | **`13.718 ms`** | `15.924 ms` | `14.597 ms` | `22.024 ms` | `31.705 ms` | — |
| **Softmax** | **`0.582 ms`** | `1.112 ms` | `1.023 ms` | `1.192 ms` | `2.045 ms` | — |
| **LayerNorm** | `0.581 ms` | **`0.567 ms`** | `0.734 ms` | `0.683 ms` | `11.364 ms` | — |
| **Full FFN (4 ops)** | **`27.892 ms`** | `37.627 ms` | `29.873 ms` | `43.092 ms` | `63.225 ms` | — |

*(Default builds remain 100% static and `PT_INTERP`-free; pass `--cuda` for NVIDIA `libcuda.so.1` PTX JIT or `--vulkan` for `libvulkan.so.1` SPIR-V 1.3 compute dispatch — `std.tensor_gpu.init()` auto-selects CUDA first, then Vulkan, then CPU.)*

**TPU / XLA (`std.xla`, StableHLO):** a TPU has no public ISA and no kernels, so there is no PTX to emit — the only backend is a **StableHLO** graph compiled by XLA. [`std/xla.core`](std/xla.core) emits those modules for the same six benchmark operations, and [`suite/tpu_bench/tpu_run.py`](suite/tpu_bench/tpu_run.py) compiles/runs them through PJRT (TPU, GPU or CPU — same code path as `jax.jit`). Every operation ships as an `_f32` **and** a `_bf16` variant (the MXU only executes bf16/int8, so `f32` is always an emulated path) at `512²`/`1024²`/`2048²`, and each run prints `STRATA_TPU_RESULT` next to a `JAX_TPU_RESULT` baseline. That comparison is **% of peak**, not kernels: on TPU all the tiling/scheduling is XLA's. See [suite/tpu_bench/README.md](suite/tpu_bench/README.md).

#### A4. Zero-libc Compression (`std.compress` vs System `gzip` & C `zlib`)

Measured on `10×` `build/stratac_all.core` (`~5.09 MB`, identical CRC-32 `1644522257`, zero `libc`, hardware `__mem_ld8/32/64` + `rep movsb`):

| Operation | STRATA `std.compress` | Throughput | Reference (System `gzip` / C `zlib`) |
|---|---:|---:|---|
| **LZ4 Decompress** | **21 ms** | **~242 MB/s** | `1.74×` faster than system `gzip -dc` (`36.5 ms`) |
| **LZ4 Compress** | **69 ms** | **~74 MB/s** | `4.35×` faster than system `gzip -c` (`300.3 ms`) |
| **CRC-32 (IEEE)** | **42 ms** | **~121 MB/s** | Python C `zlib.crc32` (PCLMULQDQ): `0.6 ms` |
| **GZIP Decompress (DEFLATE + CRC-32)** | **104 ms** | **~49 MB/s** | System `gzip -dc`: `36.5 ms` (`2.85×`) · C `zlib` in-mem: `15.1 ms` |

---

### Part B — `STRATA Core 6` (Zero-GC OOP) & `Core 7` (Slab ARC / Perceus) *(prototype `exp/core67/*`)*

Hand-lowered `.core` prototypes matching native `Core 7 → Core 6 → Core 5` lowering (Linux `x86_64`, **5-run medians**, identical checksums: `oop = 30796155964`, `churn = 3849448916`; full details & `W3–W6` SSO/CoW/fused tables in [docs/CORE6_CORE7.md](docs/CORE6_CORE7.md)):

| Mode / Language | Binary / Runtime | `oop_scene` med (min) | `churn_window` med | Memory / `deinit` |
| --- | ---: | ---: | ---: | --- |
| **STRATA `Core 6` `OPT_C6_SOA`** *(inlined `soa class`)* | **`7,092 B`** | **`37.6 ms`** (`36.7`) | **`18.8 ms`** | Zero GC, arena + `deinit` (`3M`) |
| **STRATA `Core 6` `OPT_C6_OOP`** *(inlined AoS + `scope`, no `mfence`)* | **`7,618 B`** | `46.4 ms` (`45.3`) | **`18.7 ms`** | Zero GC, arena + `deinit` (`3M`) |
| **STRATA `Core 7` `OPT_C7_REUSE`** *(inlined Perceus `rc == 1`)* | **`11,115 B`** | **`47.7 ms`** (`43.2`) | **`20.9 ms`** | Slab ARC/Perceus, no STW (`3M+1`) |
| **STRATA `Core 7` `OPT_C7_ARC`** *(inlined slab freelist, no reuse)* | **`11,368 B`** | `81.8 ms` (`61.3`) | **`31.9 ms`** | Slab ARC, no STW (`3M`) |
| **C (`gcc -O3 -march=native -s`, `malloc`+`vtable`)** | `14,568 B` + `libc` | `43.9 ms` (`43.4`) | `20.8 ms` | Manual `free` (`3M`) |
| **Java `OpenJDK 21` (warm JIT, `interface`)** | `~250 MB` JVM | `42.8 ms` (`40.8`) | `42.4 ms` | Tracing GC |
| **Node.js `v20` (V8 JIT, `class`)** | `~100 MB` runtime | `48.7 ms` (`44.8`) | `45.0 ms` | Tracing GC |
| **Rust (`rustc -C opt-level=3 native`, `Box<dyn>`)** | `420,352 B` + `libc` | `49.8 ms` (`48.4`) | `32.5 ms` | `Drop` |
| **Go `1.24.4` (`interface`, static)** | `1,454,264 B` | `77.3 ms` (`66.6`) | `41.7 ms` | Tracing GC |
| **Python `3.13` (`__slots__`, `class`)** *(prior 1×)* | `~50 MB` interp. | `2013.1 ms` | `1013.1 ms` | Refcnt + GC |

*(Additional `Core 7` feature workloads from [docs/CORE6_CORE7.md](docs/CORE6_CORE7.md): `W3 sso_strings` **`45.5 ms`** vs `74.9 ms` slab, `W4 cow_list` **`3.8 ms`** opt / `7.6 ms` call vs `32.6 ms` eager, `W5 fused_pipeline` **`17.7 ms`** vs `52.3 ms` unfused.)*

---

## Quickstart

```bash
# Bootstrap the zero-Python native toolchain (13 core binaries + 2 adapters: strata-lsp, strata-mcp)
make bootstrap

# Run programs, built-in tests, or the native W^X REPL
./strata run examples/hello.core
./strata test --all
make repl
```

---

## Layered Architecture (`Core 0` → `Core 8`, Planned `Level 9–10`): Rules & Examples per Level

Every `.core` file uses the **same extension** inside a **strict onion** — layer `N` lowers strictly into `N - 1`, and imports flow **only inward** (`caller >= dep`). Full rules, diagnostics (`E6000`–`E6010`, `E6900`), CLI (`build/strata-core-level`), and mutation report live in [docs/CORE_LEVELS.md](docs/CORE_LEVELS.md).

```text
[Level 10 (enterprise — planned)]         multi-node topology, governance, budgets, static SLA/SLO     │
  └─ [Level 9 (business — planned)]       additive app graphs, policy tables, domain workflows         │
      └─ Core 8 (pipes)                   block, @rate(in:, out:), a |> f, Ok / Buffered / Dropped     │
          └─ Core 7 (arc)                 weak, @shared, borrow, @no_rc, CoW, SSO, fused pipelines     │
              └─ Core 6 (oop)             class, value/soa class, dyn, deinit, with, ?./??, alloc_local│ imports
                  └─ Core 5               scope ar {}, for..in, slice(), UFCS Type.method(), top '?'   │ inward
                      └─ Core 4           std.arena, list/flist/strbuf/dict, Result/Option, unwrap_or  │ only
                          └─ Core 3       @pure, @no_alloc, @no_io, @mutate, defer, test, assert       │ (<=)
                              └─ Core 2   fn, var, struct, enum, table, buf, loop, match               │
                                  └─ Core 1  core1 fn, @arch, clobbers(), syscall, mfence, __mem_ld/st │
                                      └─ Core 0  raw exit / direct OS I/O / emitter substrate         ◄┘
```

| Level | Rule Summary | Runnable Examples (`43` in `examples/levels/`, plus `14` in [`examples/level8/`](examples/level8/)) |
| :---: | --- | --- |
| **`Core 0`** | Raw exit/emitter only; no `core1`, `fn`, loops, or stdlib | [`core0_raw.core`](examples/levels/core0_raw.core) · [`core0_const_exit.core`](examples/levels/core0_const_exit.core) |
| **`Core 1`** | `core1 fn`, `@arch`, `clobbers(...)`, raw intrinsics; no `fn`/loops | [`core1_asm.core`](examples/levels/core1_asm.core) · [`core1_mfence_imm.core`](examples/levels/core1_mfence_imm.core) |
| **`Core 2`** | Portable imperative core (`fn`, `struct`, `table`, `loop`, `match`); no effects/heap | [`core2_imperative.core`](examples/levels/core2_imperative.core) · [`core2_ring_buffer.core`](examples/levels/core2_ring_buffer.core) · [`core2_bitflags_fsm.core`](examples/levels/core2_bitflags_fsm.core) · [`core2_soa_stats.core`](examples/levels/core2_soa_stats.core) · [`core2_gcd_lcm.core`](examples/levels/core2_gcd_lcm.core) · [`core2_lut_crc.core`](examples/levels/core2_lut_crc.core) |
| **`Core 3`** | `@pure`, `@no_alloc`, `@no_io`, `@no_recurse`, `@mutate`, `defer`, `test`, `assert`; zero heap | [`core3_contracts.core`](examples/levels/core3_contracts.core) · [`core3_checksum_contract.core`](examples/levels/core3_checksum_contract.core) · [`core3_range_clamp.core`](examples/levels/core3_range_clamp.core) · [`core3_stack_guard.core`](examples/levels/core3_stack_guard.core) · [`core3_rate_limiter.core`](examples/levels/core3_rate_limiter.core) · [`core3_fixed_parser.core`](examples/levels/core3_fixed_parser.core) |
| **`Core 4`** | Explicit `std.arena`, `list`, `flist`, `Result`/`Option`, `unwrap_or`; no `scope`/UFCS/`?` | [`core4_arena.core`](examples/levels/core4_arena.core) · [`core4_arena_collections.core`](examples/levels/core4_arena_collections.core) · [`core4_option_lookup.core`](examples/levels/core4_option_lookup.core) · [`core4_arena_reset_loop.core`](examples/levels/core4_arena_reset_loop.core) · [`core4_flist_stats.core`](examples/levels/core4_flist_stats.core) · [`core4_dual_arena.core`](examples/levels/core4_dual_arena.core) |
| **`Core 5`** | `scope`, `for..in`, `strbuf.slice()`, `dict`, static UFCS, top-level `?`; no `class`/ARC | [`core5_ergonomics.core`](examples/levels/core5_ergonomics.core) · [`core5_scoped_vec2.core`](examples/levels/core5_scoped_vec2.core) · [`core5_strlist_slice_report.core`](examples/levels/core5_strlist_slice_report.core) · [`core5_rect_ufcs_bounds.core`](examples/levels/core5_rect_ufcs_bounds.core) · [`core5_nested_scope_pipeline.core`](examples/levels/core5_nested_scope_pipeline.core) · [`core5_strbuf_csv_row.core`](examples/levels/core5_strbuf_csv_row.core) · [`core5_matrix2x2_ufcs.core`](examples/levels/core5_matrix2x2_ufcs.core) |
| **`Core 6`** | Zero-GC OOP on explicit arena (`deinit`, `alloc_local`, sealed/dyn dispatch)*; no hidden ARC | [`core6_oop.core`](examples/levels/core6_oop.core) · [`core6_scene_oop.core`](examples/levels/core6_scene_oop.core) · [`core6_rect_area_table.core`](examples/levels/core6_rect_area_table.core) · [`core6_soa_batch.core`](examples/levels/core6_soa_batch.core) · [`core6_scoped_raii.core`](examples/levels/core6_scoped_raii.core) · [`core6_scale_transform.core`](examples/levels/core6_scale_transform.core) · [`core6_arena_checkpoint_oop.core`](examples/levels/core6_arena_checkpoint_oop.core) |
| **`Core 7`** | Slab ARC, Perceus reuse, CoW, SSO, fused pipelines* (strictly on `Core 6`) | [`core7_arc.core`](examples/levels/core7_arc.core) · [`core7_cow_sso_reuse.core`](examples/levels/core7_cow_sso_reuse.core) · [`core7_perceus_reuse.core`](examples/levels/core7_perceus_reuse.core) · [`core7_atomic_arc_lifecycle.core`](examples/levels/core7_atomic_arc_lifecycle.core) · [`core7_cow_borrow_chain.core`](examples/levels/core7_cow_borrow_chain.core) · [`core7_sso_hash_collision.core`](examples/levels/core7_sso_hash_collision.core) · [`core7_rc_reuse_chain.core`](examples/levels/core7_rc_reuse_chain.core) |
| **`Core 8`** | Pipelines: `block` (an ordinary `fn`) with **mandatory** `@rate(in:, out:)`, `a |> f` = call + implicit `Outcome` tag, `Ok`/`Buffered`/`Dropped` tri-state, static `E8020`/`E8021`/`E8024`; no runtime, no queue, no allocation | [`block_shapes.core`](examples/level8/block_shapes.core) · [`block_io_decl.core`](examples/level8/block_io_decl.core) · [`signals.core`](examples/level8/signals.core) · [`signals_out.core`](examples/level8/signals_out.core) · [`join_two.core`](examples/level8/join_two.core) · [`takes_trace.core`](examples/level8/takes_trace.core) · [`fan_in.core`](examples/level8/fan_in.core) · [`diamond.core`](examples/level8/diamond.core) · [`flow_graph.core`](examples/level8/flow_graph.core) · [`csv_pipeline.core`](examples/level8/csv_pipeline.core) · [`doc_pipeline.core`](examples/level8/doc_pipeline.core) · [`doc_pipeline_c8.core`](examples/level8/doc_pipeline_c8.core) · [`login_flow.core`](examples/level8/login_flow.core) · [`ui_flow.core`](examples/level8/ui_flow.core) · [`std.blocks`](std/blocks.core) (117 blocks) |
| **`Level 9`** *(planned)* | **Business logic (reserved):** strictly additive layer above `Core 8` — declarative `app` workflow graphs, `policy` tables (`strata.toml`), domain blocks (orders, approvals, audit), and explicit `Outcome` business boundaries without altering `Core 8` block signatures | Reserved — design constraints in [docs/CORE8.md §11](docs/CORE8.md#11-level-9-business-and-level-10-enterprise--reserved) |
| **`Level 10`** *(planned)* | **Enterprise / corporate logic (reserved):** multi-node topologies, cross-service fan-in, governance, cost/latency budgets, and declarative **SLA/SLO** attributes — verified **statically from declarations** (in the spirit of `E8020`), with no hidden distributed runtime or VM | Reserved — design constraints in [docs/CORE8.md §11](docs/CORE8.md#11-level-9-business-and-level-10-enterprise--reserved) |
| **Multi-file** | Live 6-layer onion project (`Core 7 → 6 → 5 → 4 → 3 → 2`, `strata.toml`) | [`examples/levels/onion_app/`](examples/levels/onion_app/) |

*Top-level `examples/*.core` (`38` full demos; `37` passing `--check-imports` below + `log_rotation_tags_demo`):*
- **`Core 0` (`3`):** `arith`, `exit42`, `file_io`
- **`Core 2` (`11`):** `datetime_demo`, `fib`, `functions`, `hello`, `http_server`, `modules_demo`, `os_demo`, `re_demo`, `table_simd`, `table_soa`, `types_f64`
- **`Core 3` (`4`):** `testing_demo`, `ui_login_demo`, `ui_notes_app`, `wx_exec_demo`
- **`Core 4` (`2`):** `core4_demo`, `ergonomics_demo`
- **`Core 5` (`16`):** `benchmark_studio`, `breakout_2d`, `concurrency_demo`, `core5_demo`, `game_platformer_demo`, `ipc_demo`, `log_audit_pipeline`, `log_rate_budget_demo`, `log_retry_backoff`, `log_ring_dump_demo`, `log_service_demo`, `sdup`, `strata_hop`, `tensor_bench`, `ui_dashboard_app`, `vulkan_bench`
- **`Core 7` (`1`):** `telemetry_engine` *(uses fused iterator pipeline)*

*(`*` `Core 6` and `Core 7` compile today via the standalone `build/strata-c67` lowering pass (`Core 7 → Core 6 → Core 5`, `make test-c67`) as well as `exp/core67/*` prototypes; see [docs/CORE6_CORE7.md](docs/CORE6_CORE7.md) for benchmarks, syntax, and remaining open items.)*

<details>
<summary><b>Code Examples per Level (<code>Core 0</code> – <code>Core 8</code>; full Core 8 pipelines → <code>examples/level8/</code>, <a href="docs/CORE8.md">docs/CORE8.md</a>)</b></summary>

**Core 0 — raw substrate** *(straight-line x86-64 machine code: FNV-1a hash + `file_write`, 0 functions, 0 branches, 0 loops, 0 `libc` — ~500 B static ELF64)*
```core
@core(0)
file_write(1, "STRATA Core 0: straight-line FNV-1a(\"ST\")\n")
seed = 2166136261
h1 = (seed ^ 83) * 16777619
h2 = (h1 ^ 84) * 16777619
tag = h2 & 255
exit(tag - 194)
```

**Core 1 — hardware & direct OS syscalls** *(`core1 fn`, `@arch`, explicit 4-register arithmetic, direct Linux `getpid` `syscall`, `mfence`, `clobbers`)*
```core
@core(1)
@arch(x86_64)
core1 fn sys_getpid() -> i64 clobbers(rax, rcx, r11) {
    rax = 39
    syscall
    ret
}

@arch(x86_64)
core1 fn sum4_fenced(a: i64, b: i64, c: i64, d: i64) -> i64 clobbers(rax) {
    mfence
    rax = rdi
    rax += rsi
    rax += rdx
    rax += rcx
    ret
}

file_write(1, "STRATA Core 1: direct Linux syscall + fenced 4-reg sum\n")
pid = sys_getpid()
total = sum4_fenced(pid, 10, 20, 12)
exit(total - pid - 42)
```

**Core 2 — imperative**
```core
@core(2)
struct Vec2 { x: i64, y: i64 }
fn step_val(d: i64) -> i64 {
    match d { case 0 { return 1 } else { return 0 } }
}
p = Vec2(10, 32)
exit(p.x + p.y + step_val(0) - 43)
```

**Core 3 — contracts**
```core
@core(3)
@pure @no_alloc @no_io
fn clamp_u8(x: i64) -> i64 {
    if x < 0 { return 0 }
    if x > 255 { return 255 }
    return x
}
defer print("core3_defer_done")
assert(clamp_u8(42) == 42)
```

**Core 4 — explicit arena & collections**
```core
@core(4)
import std.arena
import std.list

ar = arena.new(4096)
nums = list.make(ar, 4)
list.push(nums, 10)
list.push(nums, 32)
total = list.total(nums)
arena.destroy(ar)
exit(total - 42)
```

**Core 5 — ergonomics (`scope`, `for..in`, static UFCS, top-level `?`)**
```core
@core(5)
import std.arena

struct Point { x: i64, y: i64 }
fn Point.sum(self: Point) -> i64 { return self.x + self.y }
fn load() -> Result[i64, i64] { return Ok(10) }

off = load()?
ar = arena.new(4096)
scope ar {
    p = Point(12, 20)
    print(p.sum() + off)
}
arena.destroy(ar)
```

**Core 6 — Zero-GC OOP on explicit arena** *(lowered transparently via `strata-c67`: `interface`, `class`, `deinit`, `with`)*
```core
@core(6)
import std.arena

interface Shape {
    fn area(self) -> i64
}

class Rect : Shape {
    w: i64
    h: i64
    fn init(self, w: i64, h: i64) {
        self.w = w
        self.h = h
    }
    fn area(self) -> i64 { return self.w * self.h }
    deinit { print("rect_freed") }
}

ar = arena.new(4096)
with r = Rect.new(ar, 6, 7) {
    print(r.area())
}
arena.destroy(ar)
```

**Core 7 — Slab ARC & Perceus reuse** *(lowered transparently via `strata-c67`: `@shared class`, deterministic retain/release, zero tracing GC)*
```core
@core(7)

@shared class Item {
    val: i64
    fn init(self, v: i64) { self.val = v }
    fn get(self) -> i64 { return self.val }
    deinit { print("item_freed") }
}

a = Item.new(42)
b = a
print(b.get())
```

**Core 8 — Superblock pipelines** *(native `stratac`: `@rate(in:, out:)`, `block`, `|>`, `Outcome[T]` tri-state, static `E8020`)*
```core
@core(5)

@rate(in: R100, out: R100)
block positive(x: i64) -> Outcome[i64] {
    if x <= 0 { return Dropped(400) }
    return Ok(x)
}

@rate(in: R100, out: R1)
block scale(x: i64) -> Outcome[i64] {
    return Ok(x * 2)
}

res = 21 |> positive |> scale
match res {
    Ok(v)       { print(v) }
    Buffered(n) { print(n) }
    Dropped(e)  { exit(e) }
}
```

</details>

> **Planned above `Core 8` — Level 9 (Business) & Level 10 (Enterprise):**
> Both layers are **reserved** (no syntax or implementation yet; see [docs/CORE8.md §11](docs/CORE8.md#11-level-9-business-and-level-10-enterprise--reserved)) and constrained by two invariants so `Core 8` never needs a redesign:
> - **Level 9 (Business logic)** is strictly **additive** over `Core 8` — `app` workflow graphs, `policy` tables, domain blocks, and explicit `Outcome` business boundaries never change a `Core 8` `block` signature.
> - **Level 10 (Enterprise / corporate logic)** adds **no hidden runtime or VM** — multi-node topologies, cross-service fan-in, governance, budgets, and SLA/SLO attributes must be checkable statically from declarations, in the same spirit as `E8020`.

```bash
# Enforce layer caps, inspect features, and run the 287-assertion E2E + 100-mutant + 20-meta-mutant suite
make core-level
./build/strata-core-level --explain-core --check-imports -I . examples/levels/core5_ergonomics.core
make test-core-levels
```

---

## Explore STRATA (Docs & Hints)

| Topic | Hint | Link |
| --- | --- | --- |
| **Getting Started** | Prerequisites, `make bootstrap`, first program, `strata.toml`, REPL v4, cross-compile `--icon`, troubleshooting | [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) |
| **Language Reference** | Grammar, types, nominal handles, `match`, `Result`/`Option`/`?`, `scope`/`defer`, UFCS, effects, static compiler limits & CLI flags | [docs/LANGUAGE_REFERENCE.md](docs/LANGUAGE_REFERENCE.md) |
| **Core 8 Block Library** | 117 blocks for `block` / `@rate` / `|>` pipelines (`std.blocks`): shape, validation, rate gates, aggregation, `@rate` class algebra, diamond joins, digit math, plus dialog/UI, login & session, charts & reports, text, scheduling, CSV/JSON/HTTP & queues — `import std.blocks` | [docs/BLOCKS_REFERENCE.md](docs/BLOCKS_REFERENCE.md) |
| **Core 8 Examples** | 14 runnable pipelines: `block_shapes`, `block_io_decl`, `signals`, `signals_out`, `join_two`, `takes_trace`, `fan_in`, `diamond`, `flow_graph`, `csv_pipeline`, `doc_pipeline`, `doc_pipeline_c8`, `login_flow`, `ui_flow` | [docs/CORE8.md](docs/CORE8.md) §3–§16, [examples/level8/](examples/level8/) |
| **Standard Library Reference** | Complete API index for all **71** `std.*` modules (`0 E6010`) incl. `cuda`, `env`, `sho`, `tensor_core`, `tensor_gpu`, `tensor_nn`, `ui_render`, `game`, `physics2d`, `particles`, `tween`, `audio`, `image`, `png`, `vec`, `spirv`, `text_input`, `xla` | [docs/STDLIB_REFERENCE.md](docs/STDLIB_REFERENCE.md) |
| **2D Game Tutorial** | Zero-libc `@no_alloc` platformer guide (`std.game`, `std.physics2d`, `std.particles`, `std.tween`, `std.gfx`, `std.spirv` 64 B GPU instancing) | [docs/GAME_TUTORIAL.md](docs/GAME_TUTORIAL.md) |
| **Tools & Observability** | `test`, `log`, `dev`, `xray`, `ir`, `verify`, `fuzz`, `mutate`, `debug`, `doc`, `repl`, `fmt` (formatter v1: `--check`/`--write`/`--json`), **`strata-lsp` & `strata-mcp` adapters** | [docs/TOOLS_REFERENCE.md](docs/TOOLS_REFERENCE.md) |
| **Error Code Index** | Every diagnostic code STRATA can emit (`E1001`–`E9006`, 55 codes + `W1xxx` warnings): the condition that fires it and where it comes from — gate-checked against the sources | [docs/ERRORS.md](docs/ERRORS.md) |
| **Compatibility Matrix** | Targets (`linux-x86_64`, `windows-x86_64`, `universal-x86_64`, `linux-arm64`, `android-arm64`, `esp32-c3`), features, all **71** stdlib modules, verification honesty & stability | [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) |
| **Architecture & Toolchain** | Strict onion (`Core 0..8`, planned `Level 9–10`; native lowering `Core 8 → Core 5 → Core 0`), 24-file compiler map, 13 core binaries (`+strata-core-level`, `strata-c67`, `strata-repl`, `strata-fmt`) + 2 adapters (`strata-lsp`, `strata-mcp`), PE32+ `.rsrc`, `STRACAP`, REPL v4, Golden Rules G1–G9 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| **Language Tutorial** | 30-chapter step-by-step guide from `hello.core` to `std.net` v2, `.spkg`, `--icon`, seccomp, `std.tensor`, `--vulkan` & REPL v4 | [docs/TUTORIAL.md](docs/TUTORIAL.md) |
| **Packages & Registry** | Pure-STRATA `.spkg` package manager (`strata-pkg`), SemVer 2.0.0 ranges, transitive resolution, Ed25519 & HMAC-SHA256 index signing & cache | [docs/PACKAGES.md](docs/PACKAGES.md) |
| **Core 0–7 Levels & Enforcer** | Strict onion diagram, `@core(N)` / `strata.toml` / `--max-core` rules, `E6000`–`E6010` / `E6900`, `strata-core-level`, 43 runnable examples + 6-layer `onion_app` & mutation report (Level 8 is not a `@core` layer: its checks live in `stratac` as `E8020`–`E8024` — see [docs/CORE8.md](docs/CORE8.md)) | [docs/CORE_LEVELS.md](docs/CORE_LEVELS.md) |
| **Core 6 & Core 7 Prototype** | Two-layer Zero-GC OOP + Perceus ARC/slab/CoW/SSO design and 7-language `W1`–`W6` benchmarks | [docs/CORE6_CORE7.md](docs/CORE6_CORE7.md) |
| **Core 4 & Core 5 Ergonomics** | Explicit arenas, `scope a { ... }`, nominal handles (`type Name = i64`), `for ... in`, static UFCS, top-level `?` vs Python/Java/Rust | [docs/CORE4_CORE5.md](docs/CORE4_CORE5.md) |
| **Memory & Layer Contract** | Formal `Core 2` portable anchor, W^X invariants, and effect system (`@pure`, `@no_alloc`, `@no_io`, `@no_syscall`) | [docs/CORE2_CONTRACT.md](docs/CORE2_CONTRACT.md) |
| **AI Agents & JSON Protocol** | `./strata features`, `--json` schema, verified syntax rules, and procedural agent skill | [AGENTS.md](AGENTS.md) · [SKILL.md](skills/strata/SKILL.md) |
| **Runnable Examples & Suite** | Verified `.core` demos (`core4/5_demo`, `tensor_bench`, `vulkan_bench`, `ui_notes_app`, `ipc_demo`) and 15-project benchmark/quality suite | [examples/](examples/) · [suite/](suite/) |
| **Android & Vulkan SDF UI (`arm64-v8a`)** | Static `android-arm64` Termux/CLI guide plus zero-Kotlin/NDK/GLSL `NativeActivity` CPU + Vulkan 1.1 / SPIR-V 1.3 SDF + `ADRP+ADD` PIC + CI | [docs/ANDROID.md](docs/ANDROID.md) · [docs/ANDROID_VULKAN.md](docs/ANDROID_VULKAN.md) |
| **Code Review & Debt Audit** | P0/P1 bug hunt (incl. `ANativeActivityCallbacks` ABI fix), G5 anti-monster & duplication tables, G7 headroom, honest verification matrix | [docs/CODE_REVIEW.md](docs/CODE_REVIEW.md) |
| **ESP32-C3 Bare-Metal (RV32IM)** | Zero-C native `esp32-c3` `0xE9` firmware image (`chip_id=5`, WDT disable, UART0, GPIO, MMIO), honest boundaries & Android audit | [docs/ESP32.md](docs/ESP32.md) |
| **Roadmap & History** | Completed milestones, open items, and round-by-round changelog | [docs/ROADMAP.md](docs/ROADMAP.md) · [CHANGELOG.md](CHANGELOG.md) |
