<p align="center">
  <img src="docs/assets/logo.png" alt="STRATA Logo" width="180" />
</p>

<h1 align="center">STRATA</h1>

<p align="center">
  <strong>Layered native programming system:</strong> <code>Core 0..8</code> strict onion (native <code>stratac</code> <code>Core 8 → Core 5 → Core 0</code> + standalone <code>strata-c67</code> <code>Core 7 → Core 6 → Core 5</code>) → Linux ELF64 · Windows PE32+ · 1-File Linux + Windows <code>x86_64</code> SUEF v1 Binaries.<br/>
  Zero <code>libc</code> · Zero GC in <code>Core 0–5</code> (no tracing GC at any level: <code>Core 6</code> arena + <code>deinit</code>, <code>Core 7</code> slab ARC/Perceus) · Zero VM · Zero internal FFI.
</p>

<p align="center">
  <strong>v0.9.110</strong> (2026-12-29) · <strong>117</strong> Core 8 blocks · <strong>72</strong> <code>std.*</code> modules · <code>120</code> test files / <code>414</code> tests · Windows PE32+ + Linux ELF64
</p>

<p align="center">
  <a href="docs/GETTING_STARTED.md">Getting Started</a> ·
  <a href="docs/TUTORIAL.md">Tutorial</a> ·
  <a href="docs/LANGUAGE_REFERENCE.md">Language Reference</a> ·
  <a href="docs/STDLIB_REFERENCE.md">Stdlib (72)</a> ·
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

### 1. Real-World End-to-End Benchmark Suite (`benchmarks/real/`, History in `benchmark_log.jsonl`)

14 realistic CPU & GPU workloads with deterministic checksums, append-only performance history ([benchmark_log.jsonl](benchmark_log.jsonl)), zero-Python runner & CI regression gate ([scripts/bench_real.sh](scripts/bench_real.sh), `--check`, `--strict`, `--import`), and head-to-head external harness ([benchmarks/real/compare_external.py](benchmarks/real/compare_external.py)).

Measured on Linux `x86_64` (**Intel Core i5-8265U 4C/8T** + **Intel UHD Graphics 620** Vulkan; `gcc`, `rustc -O`, `go`, SQLite 3, PyTorch CPU, `llama.cpp` CPU, TensorFlow CPU; FP32 for ML/GPU; lower ms is better):

| # | Workload | **STRATA** | Rust `-O` | C `-O2` | C `-O3` | Go | PyTorch | `llama.cpp` | TensorFlow | STRATA Result |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | **[cpu_csv_etl](benchmarks/real/cpu_csv_etl.core)** (`200K` CSV rows ETL) | **10.04 ms** | 10.22 ms | 10.75 ms | 7.64 ms | 10.55 ms | — | — | — | **Faster than Rust `-O`, Go & C `-O2`** (`513 MB/s`) |
| 2 | **[cpu_kv_engine](benchmarks/real/cpu_kv_engine.core)** (`300K` KV ops, 64K table) | **8.26 ms** | 7.02 ms | 7.19 ms | 5.66 ms | 16.34 ms | — | — | — | **`~2×` faster than Go**, `85%` of Rust |
| 3 | **[cpu_json_stream](benchmarks/real/cpu_json_stream.core)** (`50K` NDJSON stream) | **4.78 ms** | 5.28 ms | 5.48 ms | 6.04 ms | 10.28 ms | — | — | — | **`#1` — beats Rust, C `-O2`/`-O3` & Go** (`651 MB/s`) |
| 4 | **[cpu_db_engine](benchmarks/real/cpu_db_engine.core)** (`200K` OLTP+OLAP DB) | **12.73 ms** | 9.49 ms | 8.68 ms | 8.95 ms | 10.46 ms | — | — | — | **`45.6×` vs SQLite 3 (`580.6 ms`)**, `39.3M ops/s` |
| 5 | **[cpu_db_olap_join](benchmarks/real/cpu_db_olap_join.core)** (`32K×300K` Hash Join + Top-32) | **1.96 ms** | 0.92 ms | 1.03 ms | 0.95 ms | 1.04 ms | — | — | — | **`38.9×` vs SQLite 3 (`76.3 ms`)**, `162M ops/s` |
| 6 | **[cpu_transformer_block](benchmarks/real/cpu_transformer_block.core)** (`S=128 D=256 H=8` 4T) | **1.44 ms** | — | — | — | — | 3.42 ms | — | 5.31 ms | **`#1` — `2.38×` vs PyTorch oneDNN, `3.69×` vs TF!** |
| 7 | **[gpu_transformer_prefill](benchmarks/real/gpu_transformer_prefill.core)** (`S=256 D=512 FFN=2048`) | **7.99 ms** | — | — | — | — | 8.07 ms | 9.28 ms | 10.68 ms | **`#1` — beats PyTorch, `llama.cpp` & TF** |
| 8 | **[gpu_llm_decode](benchmarks/real/gpu_llm_decode.core)** (`M=8 D=1024 FFN=2048`) | **1.06 ms** | — | — | — | — | 1.49 ms | 0.96 ms | 2.51 ms | **`+41%` vs PyTorch, `2.37×` vs TF** (`7,554 tok/s`) |
| 9 | **[gpu_mlp_train](benchmarks/real/gpu_mlp_train.core)** (`37K` params, 100 SGD steps) | **41.81 ms** | — | — | — | — | 61.49 ms | — | 83.44 ms | **`#1` — `+47%` vs PyTorch, `2.0×` vs TF** |
| 10 | **[gpu_sho_ingest](benchmarks/real/gpu_sho_ingest.core)** (`8×512²` CPU norm+GPU) | **18.54 ms** | — | — | — | — | 14.31 ms | 15.71 ms | 28.57 ms | **`+54%` vs TF** (`3.20×` speedup via `std.sho`) |
| 11 | **[gpu_deep_net_train](benchmarks/real/gpu_deep_net_train.core)** (`2.13M` params, 4 layers, 20 steps) | **289.14 ms** | — | — | — | — | 273.94 ms | — | 280.80 ms | **`95%` PyTorch / `97%` TF** on 15W UHD 620 |
| 12 | **[gpu_large_net_train](benchmarks/real/gpu_large_net_train.core)** (`16.9M` params, 6 layers, 10 steps) | **2286.7 ms** | — | — | — | — | 1887.8 ms | — | 1947.3 ms | **`83–85%` PyTorch/TF** (~260 GF, 15W UHD 620) |
| 13 | **[gpu_xlarge_net_train](benchmarks/real/gpu_xlarge_net_train.core)** (`67.6M` params, 6 layers, 5 steps) | **4966.8 ms** | — | — | — | — | 3291.1 ms | — | 3602.4 ms | **`~520 GFLOPs`** in ~420 MB VRAM (`66–73%` on 15W UHD 620) |
| 14 | **[gpu_flash_attention](benchmarks/real/gpu_flash_attention.core)** (`H=8 S=512 D=64` causal) | **6.72 ms** | — | — | — | — | 3.91 ms | — | 10.88 ms | **`1.62×` faster than TF** (exact `f64` verified) |

**Kaggle Xeon + NVIDIA Tesla T4 (FP32 `--cuda` pure-STRATA PTX 7.0 JIT vs C, PyTorch `2.11+cu130`, TensorFlow `2.21` — imported into [benchmark_log.jsonl](benchmark_log.jsonl)):**

| # | Workload | **STRATA (`--cuda` / CPU 4T)** | C `-O2` | C `-O3` | PyTorch (`cu130`) | TensorFlow (`2.21`) | STRATA Result on Tesla T4 |
|---|---|---:|---:|---:|---:|---:|---|
| 1 | **`cpu_csv_etl`** (`200K` CSV rows) | **6.58 ms** (`766 MB/s`) | 6.92 ms | 6.32 ms | — | — | **Beats C `-O2`**, `96%` C `-O3` |
| 2 | **`cpu_kv_engine`** (`300K` KV ops) | **5.29 ms** (`56.7M ops/s`) | 4.32 ms | 4.42 ms | — | — | `82%` of C `-O2` |
| 3 | **`cpu_json_stream`** (`50K` NDJSON) | **2.87 ms** (`1,051 MB/s`) | 3.03 ms | 3.09 ms | — | — | **`#1` — >1 GB/s, beats C `-O2` & C `-O3`!** |
| 4 | **`cpu_db_engine`** (`200K` OLTP+OLAP DB) | **7.11 ms** (`70.3M ops/s`) | 4.87 ms | 4.55 ms | — | — | **`53.5×` faster than SQLite 3 (`380.3 ms`)!** |
| 5 | **`cpu_db_olap_join`** (`32K×300K` Hash Join + Top-32) | **2.51 ms** (`132.6M ops/s`) | 1.17 ms | 1.18 ms | — | — | **`40.8×` faster than SQLite 3 (`102.5 ms`)!** |
| 6 | **`cpu_transformer_block`** (`S=128 D=256`) | **2.19 ms** (`58.4k tok/s`) | — | — | 2.67 ms | 5.52 ms | **`#1` — beats PyTorch oneDNN & `2.5×` vs TF!** |
| 7 | **`gpu_transformer_prefill`** (`S=256 D=512`) | **0.63 ms** (`404k tok/s`) | — | — | `0.66 / 0.58 ms` | 1.81 ms | **`2.87×` vs TensorFlow, `92%` PyTorch CUDAGraph!** |
| 8 | **`gpu_llm_decode`** (`M=8 D=1024`) | **0.169 ms** (`47.3k tok/s`) | — | — | `0.18 / 0.17 ms` | 0.74 ms | **`#1` — ties PyTorch CUDAGraph, beats eager, `4.35×` vs TF!** |
| 9 | **`gpu_mlp_train`** (`37K` params, 100 steps) | **21.14 ms** (`4,730 steps/s`) | — | — | 187.33 ms | 56.90 ms | **`#1` — `8.8×` faster than PyTorch, `2.68×` vs TF!** (CUDA Graph) |
| 10 | **`gpu_sho_ingest`** (`8×512²` Dual-Stream) | **10.71 ms** (`746 b/s`) | — | — | 11.00 ms | 10.16 ms *(GPU norm)* | **Beats PyTorch CUDA!** |
| 11 | **`gpu_deep_net_train`** (`2.13M` params, 20 steps) | **29.99 ms** (`666 steps/s`) | — | — | 27.96 ms | 22.81 ms | **`92%` PyTorch cuBLAS** (CUDA Graph + v4 `matmul_nt`, 0 cuBLAS) |
| 12 | **`gpu_large_net_train`** (`16.9M` params, 10 steps) | **131.40 ms** (`76 steps/s`) | — | — | 116.71 ms | 113.88 ms | **`89%` PyTorch cuBLAS** (v4 `matmul_nt`, ~260 GF, 0 cuBLAS) |
| 13 | **`gpu_xlarge_net_train`** (`67.6M` params, 5 steps) | **179.47 ms** (`26 steps/s`) | — | — | 193.48 ms | 177.39 ms | **`#1` vs PyTorch — `+7.8%` faster than cuBLAS, `98.8%` TF!** (~520 GF) |
| 14 | **`gpu_flash_attention`** (`H=8 S=512 D=64` causal) | **0.633 ms** (`809k tok/s`) | — | — | 0.44 ms | 2.07 ms | **`3.23×` faster than TF GPU!** (2-Row/Warp PTX 7.0 FlashAttention-2) |

Reproduce or check for regressions: `./scripts/bench_real.sh` · `./scripts/bench_real.sh --check [--strict]` · Windows: `scripts\bench_real.bat` · remote/Kaggle import: `./scripts/bench_real.sh --print-jsonl > t4.jsonl` → `./scripts/bench_real.sh --import t4.jsonl`.

**The PyTorch/TensorFlow numbers above are a past run, not a recorded one.** The machinery to store them exists and works: `benchmarks/real/compare_external.py` emits `REAL_BENCH ... backend=<name>` lines for each external baseline and `scripts/bench_real.sh --import` writes them into [benchmark_log.jsonl](benchmark_log.jsonl) next to STRATA's own `cpu`/`vulkan`/`cuda` rows. But those rows are **not in the log** - the import was never run - so the numbers in the table above have no record behind them and cannot be re-checked or compared against a later run.

Re-import them to make the table reproducible:

```bash
STRATA_BENCH_HOST='Kaggle-Tesla-T4' python3 benchmarks/real/compare_external.py | tee compare.txt
grep '^REAL_BENCH ' compare.txt > ext.txt
./scripts/bench_real.sh --import ext.txt --host 'Kaggle-Tesla-T4'
```

The `--host` value must match the one the STRATA rows were recorded with, or the imported rows land under a different name and compare against nothing. Gate `G10` in `scripts/check_golden.sh` fails while the README names an external backend that the log does not contain.

```bash
python3 benchmarks/real/compare_external.py | grep '^REAL_BENCH' | ./scripts/bench_real.sh --import
```

External comparators are **excluded from the `--check` regression baseline**: a slower PyTorch release says nothing about STRATA, so comparing `torch` rows against their own previous run would report a third-party change as our regression. `--check` only tracks STRATA's own backends.
*(Methodology notes: all ML/GPU tables run pure FP32; `cpu_csv_etl`/`cpu_kv_engine`/`cpu_json_stream` (fixed-schema NDJSON scanner)/`cpu_db_*` run identical algorithms with exact checksum verification against C/Rust/Go, while SQLite 3 is shown as a full SQL/B-tree reference baseline; on the Intel UHD 620 laptop, STRATA uses `--vulkan` iGPU while PyTorch/TF/llama.cpp run on CPU. Default builds remain 100% static and `PT_INTERP`-free; pass `--cuda` for NVIDIA `libcuda.so.1` PTX JIT or `--vulkan` for `libvulkan.so.1` SPIR-V 1.3 compute dispatch — `std.tensor_gpu.init()` auto-selects CUDA → Vulkan → CPU. Additional prototype benchmarks: `Core 6/7` OOP & slab ARC/Perceus in [docs/CORE6_CORE7.md](docs/CORE6_CORE7.md), TPU/XLA StableHLO in [suite/tpu_bench/README.md](suite/tpu_bench/README.md).)*

### 2. Zero-libc Compression (`std.compress` vs System `gzip` & C `zlib`)

Measured on `10×` `build/stratac_all.core` (`~5.09 MB`, identical CRC-32 `1644522257`, zero `libc`, hardware `__mem_ld8/32/64` + `rep movsb`):

| Operation | STRATA `std.compress` | Throughput | Reference (System `gzip` / C `zlib`) |
|---|---:|---:|---|
| **LZ4 Decompress** | **21 ms** | **~242 MB/s** | `1.74×` faster than system `gzip -dc` (`36.5 ms`) |
| **LZ4 Compress** | **69 ms** | **~74 MB/s** | `4.35×` faster than system `gzip -c` (`300.3 ms`) |
| **CRC-32 (IEEE)** | **42 ms** | **~121 MB/s** | Python C `zlib.crc32` (PCLMULQDQ): `0.6 ms` |
| **GZIP Decompress (DEFLATE + CRC-32)** | **104 ms** | **~49 MB/s** | System `gzip -dc`: `36.5 ms` (`2.85×`) · C `zlib` in-mem: `15.1 ms` |

---

## Quickstart

```bash
# Linux x86_64: bootstrap the zero-Python native toolchain (13 core binaries + 2 adapters: strata-lsp, strata-mcp)
make bootstrap

# Run programs, built-in tests, or the native W^X REPL
./strata run examples/hello.core
./strata test --all
make repl
```

```bat
:: Windows x86_64 (cmd.exe, zero Python / zero MinGW / zero LLVM)
scripts\bootstrap.bat
strata.bat run examples\hello.core
scripts\test.bat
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
| **Standard Library Reference** | Complete API index for all **72** `std.*` modules (`0 E6010`) incl. `cuda`, `env`, `sho`, `tensor_core`, `tensor_gpu`, `tensor_nn`, `ui_render`, `window`, `game`, `physics2d`, `particles`, `tween`, `audio`, `image`, `png`, `vec`, `spirv`, `text_input`, `xla` | [docs/STDLIB_REFERENCE.md](docs/STDLIB_REFERENCE.md) |
| **2D Game Tutorial** | Zero-libc `@no_alloc` platformer guide (`std.game`, `std.physics2d`, `std.particles`, `std.tween`, `std.gfx`, `std.spirv` 64 B GPU instancing) | [docs/GAME_TUTORIAL.md](docs/GAME_TUTORIAL.md) |
| **Tools & Observability** | `test`, `log`, `dev`, `xray`, `ir`, `verify`, `fuzz`, `mutate`, `debug`, `doc`, `repl`, `fmt` (formatter v1: `--check`/`--write`/`--json`), **`strata-lsp` & `strata-mcp` adapters** | [docs/TOOLS_REFERENCE.md](docs/TOOLS_REFERENCE.md) |
| **Error Code Index** | Every diagnostic code STRATA can emit (`E1001`–`E9006`, 57 codes + `W1xxx` warnings): the condition that fires it and where it comes from — gate-checked against the sources | [docs/ERRORS.md](docs/ERRORS.md) |
| **Compatibility Matrix** | Targets (`linux-x86_64`, `windows-x86_64`, `universal-x86_64`, `linux-arm64`, `android-arm64`, `esp32-c3`), features, all **72** stdlib modules, verification honesty & stability | [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) |
| **Architecture & Toolchain** | Strict onion (`Core 0..8`, planned `Level 9–10`; native lowering `Core 8 → Core 5 → Core 0`), 37-file compiler map, 13 core binaries (`+strata-core-level`, `strata-c67`, `strata-repl`, `strata-fmt`) + 2 adapters (`strata-lsp`, `strata-mcp`), PE32+ `.rsrc`, `STRACAP`, REPL v4, Golden Rules G1–G9 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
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
