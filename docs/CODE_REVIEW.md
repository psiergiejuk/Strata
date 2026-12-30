# STRATA Code Review, Bug Hunt & Technical Debt Audit

Refreshed: **`2026-12-30`** (`v0.9.110`+ on `main`). Section 1 preserves the historical bug-hunt record from `a240979` (`2026-12-23`); Sections 2–4 reflect the live tree (**72** `std/*.core` modules, **24** `compiler/src/*.core` files, **35** CLI commands, **120** test files / **414** discovered tests (408 passed in this restricted environment; `test_net` needs socket behavior), **89,235** `.core` lines across `compiler/src + tools + std` and **118,001** lines across all 402 `.core` files).

> For live runtime numbers always run `./strata features` and `./strata test --all`; `scripts/docs_doctor.sh` (run as `scripts/test.sh` group `[41/41]`) enforces doc/tree parity across the living docs (and skips this audit log by design).

---

## 1. Historical Bug Hunt Record (`a240979`, Fixed)

### P0 — Critical (CI bootstrap outage / real-device crash / silent CI blind spot)

| ID | Location | Defect | Fix Applied |
|---|---|---|---|
| **BUG-0** | `Makefile` + `scripts/bootstrap_diag.sh` + `.github/workflows/{ci,android-vulkan}.yml` | **`make bootstrap` failed on fresh checkouts with `./build/stratac1: No such file or directory` (`Error 127`)**: legacy seed `bin/stratac` (`6033e7e`, `324 KB`) had `buf src[524288]` without a truncation check, while awk-stripped `build/stratac_all.core` grew to `528,606 B`. | `Makefile` strips leading indentation in `$(STRATAC_SRC)` and depends on `Makefile`; pure-POSIX `scripts/bootstrap_diag.sh` validates exit code, ELF header, SHA-256, and fixed-point diff; seed promoted to `bin/linux/stratac` (`658 KB`) + `bin/win/stratac.exe` (`693 KB`). |
| **BUG-1** | `examples/android_ui/native_vulkan.core` (`off_on_create`) | **Shifted `ANativeActivityCallbacks` offsets** on `arm64-v8a` (`onResume`/`onPause`/`onDestroy` shifted by 16 bytes; focus change destroyed the Vulkan surface). | Corrected to exact NDK LP64 offsets: `onResume=0x08`, `onPause=0x18`, `onDestroy=0x28`. |
| **BUG-2** | `.github/workflows/android-vulkan.yml` (`android-apk-16k` & `spirv-and-lavapipe`) | Two silent CI skips: wrong APK filenames behind `if test -f`, and `test_vulkan.core` ran without `--vulkan`. | Checked exact `build/strata_native.apk` / `build/strata_vulkan.apk` with mandatory `test -f`, installed `zip`, passed `--vulkan`, and failed on `SKIP vulkan runtime unavailable`. |
| **BUG-3** | `examples/android_ui/native_vulkan.core` (`emit_vk_swapchain`) | Hardcoded `minImageCount = 2` and no zero-extent guard. | Guarded `width == 0 \|\| height == 0`; clamped `minImageCount` to `[max(2, caps.minImageCount), min(4, caps.maxImageCount or 4)]`. |
| **BUG-4** | `examples/android_ui/native_vulkan.core` (`emit_vk_render`) | `vkAcquireNextImageKHR` treated `VK_SUBOPTIMAL_KHR` as fatal skip instead of consuming `sem_acq` and rebuilding. | Added `B_SUBOPT` (`0x0A4`) handling: complete frame then recreate swapchain after present. |
| **BUG-5** | `examples/android_ui/native_vulkan.core` (`off_vsync`, `off_res`, `off_wc`, `off_des`, `off_wd`) | Duplicate concurrent VSync loops, `B_PAUSED` not cleared in `off_wc`, unchecked `vkDestroySurfaceKHR`. | Added `B_VSYNC_ARMED` single-flight guard, cleared `B_PAUSED`, guarded `B_INST != 0`. |
| **BUG-6** | `examples/android_ui/native_vulkan.core` (`emit_vk_render`) | Wrong `VkResult` hex constants (`0xC46535F4`/`0x3B9ACA0B` off by `0x3E0`). | Replaced with exact `0xC4653214` (`VK_ERROR_OUT_OF_DATE_KHR`) and `0x3B9ACDEB` (`VK_SUBOPTIMAL_KHR`). |
| **BUG-7** | `examples/android_ui/native_vulkan.core` (`emit_vk_render`, `emit_vk_init_ssbo`, `off_vk_dall`) | SSBO CPU/GPU data race before `vkWaitForFences`; incomplete teardown; unchecked `HOST_VISIBLE` fallback. | Moved `emit_vk_fill_batch()` after waiting on both fences; added `vkFlushMappedMemoryRanges` fallback + full reverse-order null-checked `off_vk_dall` teardown. |
| **BUG-8** | `std/spirv.core` (`emit_sprite_uv_vert`) | SSBO slot `13` (`flags`) was ignored in shader code. | Wired `bit0=flip_x`, `bit1=flip_y` (`2932 B`, verified across all 16 `flags × vid` combinations). |
| **BUG-9** | `std/particles.core` (`step`) | Linear drag clamp `fmax(0.0, 1.0 - drag * dt)` collapsed velocity on large timesteps. | Replaced with `math.exp(-drag * dt)` when `drag > 0.0`. |
| **BUG-10** | `examples/strata_hop.core` | Unused `g_last_inst`, missing `GAME OVER` banner, late win capture, hardcoded `/tmp/`. | Added zero-heap config/level loaders, `--out-dir`, `GAME OVER` banner, and fixed win capture timing. |

*(Earlier P0 fix merged in `d3ffa36`: `zero_scr(624)` signed 7-bit `imm7` wrap in `native_vulkan.core`, replaced with post-index `STP xzr, xzr, [x10], #16` = `0xA8817D5F`. Later fixes in `v0.9.101–v0.9.109`: `parse_primary` and `parse_stmt` decomposed, `f64` struct field typing fixed, struct-by-value parameters and function pointers shipped, legacy `60_repl.core` removed.)*

---

## 2. Current Open Gaps & Risks

| Priority | Area | Description |
|---|---|---|
| **P1** | `@must_close` enforcement (`compiler/src/`) | `@no_alloc`, `@no_io`, `@no_syscall`, and `@pure` are now enforced transitively (`E2011` in `75_analysis.core`, and 108 false `@no_alloc` annotations on `mmap`-calling functions in `std/` and `tools/` were cleaned up). `@must_close` is still parsed without leak diagnostics yet (pending path-sensitive handle tracking). |
| **P1** | G5 ratchet pressure (`tools/strata_pkg.core`, `30_symbols_expr.core`, `40_stmt_fn.core`) | Several hot files sit within `0–40` lines of their G5 ceilings: `tools/strata_pkg.core` (`2,760 / 2,760` L — **0 headroom**), `std/tensor_core.core` (`1,589 / 1,600` L), `std/spirv.core` (`1,549 / 1,550` L), `std/cuda.core` (`1,548 / 1,550` L), `37_inline_tco.core` (`1,548 / 1,550` L), `30_symbols_expr.core` (`3,458 / 3,470` L), and `emit_call()` (`364 / 365` L — **1 line headroom**). Next feature work here should split modules/helpers instead of bumping ratchets. |
| **P1** | `benchmarks/real/compare_external.py` | PyTorch warmup (all 4 GPU training workloads) and `CUDAGraph` parity (`gpu_mlp_train`, `gpu_deep_net_train`) were added on `2026-12-30`; Kaggle Tesla T4 numbers in `README.md` should be refreshed from a clean re-run so PyTorch eager/graph and `benchmark_log.jsonl` stay 1:1 synced. |
| **P1** | `native_vulkan.core` (`oldSwapchain`) | Swapchain recreation destroys the old swapchain with `vkDeviceWaitIdle` instead of passing `oldSwapchain` directly (safe on mobile tile GPUs, causes brief stall on rotation). |
| **P1** | `std/spirv.core` (`emit_ui_batch_frag`) | Caller must ensure `radius <= min(half_w, half_h)`; shader does not clamp `radius`, and widget slots `14` (`shadow_px`) / `15` (`flags`) are reserved without implementation yet. |
| **P2** | Windows `.bat` scripts | `strata.bat`, `install.bat`, `scripts/{bootstrap,test,bench_real}.bat`, `tests/{test_core_levels,test_c67}.bat`, `pack_repo.bat`, and `editors/vscode/build_vsix.bat` were added and statically verified (CRLF, labels, zero-Python), but need a live Windows `x86_64` CI/host execution pass. |
| **P2** | `std/png.core` | Encoder writes stored (uncompressed `BTYPE=0`) zlib blocks (~`961 KB` per `640×384` RGBA8 PNG); fixed-Huffman `BTYPE=1` compression would cut screenshot sizes dramatically. |
| **P2** | `tools/strata_cli.core` | `strata run` does not forward runtime CLI flags (`--play`, `--no-files`, `--out-dir`, `-- ...`) to the executed binary. |
| **P2** | `compiler/src/` | Known stage-2 edge cases: float `const` stores raw IEEE-754 bits in `i64`; malformed identifier tokens like `view_w()_I` can silently evaluate as `0`; nested `if/else if` string expressions break parsing; function pointers not yet lowered on `linux-arm64`/`esp32-c3`; closures not yet implemented. |
| **P2** | `compiler/src/81_arm64_stmt.core` | `ADRP + ADD` relocations, opt-in `--vulkan` PIE `ET_DYN` dynamic ELF64 (`PT_INTERP=/system/bin/linker64` + `DT_NEEDED: libdl.so` + `libc.so`), and **full native ARM64 self-hosting (`build/arm64/stratac`, `1,028 KB`, Stage 1 == Stage 2 in `~110 ms`, bit-identical cross-arch `x86_64` output)** are shipped: 7 native ARM64 binaries (`stratac`, `strata-fmt`, `strata-doc`, `strata-c67`, `strata-core-level`, `strata-exec`, `strata-pack`), 5 CPU benchmarks (`5/5` x86-64 parity), and 7 Vulkan GPU benchmarks (`gpu_transformer_prefill`..`gpu_xlarge_net_train` up to 67.6M params on Samsung Xclipse 940 RDNA 3) execute natively on Android ARM64 without QEMU. Emitting full `ET_DYN` shared libraries from arbitrary `.core` code and adding an ARM64 GitHub CI runner remain future work. |
| **P2** | `std/` scope vs packages | `std/` now holds 72 modules including specialized domains (`cuda`, `spirv`, `vulkan`, `xla`, `tensor_*`, `physics2d`, `particles`, `wayland`). Moving heavy domain libraries into `.spkg` packages over time will reduce core maintenance load and dogfood `strata-pkg`. |

---

## 3. Anti-Monster & Duplication Audit (`2026-12-30`, 89,235 core/tools/std lines; 118,001 repo-wide)

All files and functions pass `scripts/check_golden.sh` **G5**, under per-file and per-function ratchets:

### Largest Files (Live Line Counts vs G5 Ratchet)

| Lines | G5 Limit | Headroom | File | Notes |
|---:|---:|---:|---|---|
| **4,835** | 4,900 | 65 | `tools/strata_cli.core` | CLI monolith — primary candidate to split by subcommand group |
| **3,834** | 3,860 | 26 | `compiler/src/40_stmt_fn.core` | `parse_stmt()` moved to `41_stmt_parts.core` (`1,421 / 1,440` L) in v0.9.102 |
| **3,458** | 3,470 | 12 | `compiler/src/30_symbols_expr.core` | `parse_primary()` split in v0.9.102; extract `f64` formatting next |
| **2,760** | 2,760 | **0** | `tools/strata_pkg.core` | At exact ceiling — split JSON index parser / registry client |
| **1,589** | 1,600 | 11 | `std/tensor_core.core` | Extract `f64` row ops (`softmax`, `mse_loss`) to `tensor_row64` |
| **1,559** | 1,650 | 91 | `std/blocks.core` | 117-block Core 8 catalogue + `[]u8` helpers |
| **1,549** | 1,550 | **1** | `std/spirv.core` | Default `std/` ceiling (`1,550` L) |
| **1,548** | 1,550 | **2** | `std/cuda.core` | Pure-STRATA PTX 7.0 emitters + CUDA Graphs |
| **1,548** | 1,550 | **2** | `compiler/src/37_inline_tco.core` | Inlining & TCO pass |
| **1,555** | 1,560 | **5** | `compiler/src/36_loop_opt.core` | Loop optimizations & auto-vectorization |
| **1,546** | 1,550 | **4** | `std/vulkan.core` | Opt-in Vulkan 1.3 compute/graphics dispatch |
| **1,545** | 1,550 | **5** | `std/wayland.core` | Zero-`libc` Wayland client |
| **1,539** | 1,550 | 11 | `std/tensor_nn.core` | Multi-threaded `f32` NN ops |
| **1,532** | 1,550 | 18 | `std/tensor_gpu.core` | Unified CUDA → Vulkan → CPU GPU tensor front-end |
| **1,532** | 1,550 | 18 | `compiler/src/35_simd_kernels.core` | Dominated by `try_emit_simd_intrinsic()` |

*(Removed since earlier review: `compiler/src/60_repl.core` `1,502 L` deleted in v0.9.1; `std/tensor.core` reduced from `2,698 L` to `445 L` after splitting `tensor_core`/`tensor_nn`/`tensor_gpu`.)*

### Largest Functions (Measured via G5 `awk` Rules)

| Lines | G5 Limit | Location | Function |
|---:|---:|---|---|
| **1,452** | 1,550 | `compiler/src/35_simd_kernels.core:14` | `try_emit_simd_intrinsic()` |
| **431** | 566 | `std/spirv.core:411` | `emit_matmul_f32()` |
| **364** | 365 | `compiler/src/30_symbols_expr.core:774` | `emit_call()` (**1 line under ceiling**) |
| **335** | 340 | `compiler/src/20_lexer.core:199` | `lex_range()` |
| **302** | 340 | `compiler/src/50_emitters.core:907` | `build_pe64()` |
| **299** | 340 | `tools/strata_pkg.core:2268` | `_sync_or_update()` |
| **293** | 340 | `compiler/src/80_arm64.core:200` | `a64_parse_atom()` |
| **281** | 340 | `tools/strata_c67_rt.core:52` | `emit_c7_helpers()` |
| **268** | 340 | `tools/strata_cli.core:4028` | `_run_test_dir()` |
| **251** | 340 | `std/vulkan.core:369` | `init()` |

*(Previously top-3 monoliths `parse_primary()` and `parse_stmt()` are now `18 L` and `60 L`, locked at strict G5 ceilings of `40 L` and `70 L`.)*

### Cross-File Helper Duplication (outside `tests/`)

- **`_wr8` / `_rd8` / `_rd_u8` across `std/`:** `std/audio.core`, `std/fmt.core`, `std/image.core`, `std/png.core`, `std/re.core`, `std/spkg.core`, `std/net.core`, `std/sha256.core`, `std/vulkan.core` (unlike `tools/`, `std/` is not yet checked by G6).
- **`_puts` / `_cstr_eq` across `tools/`:** candidates to consolidate in `tools/strata_common.core`.
- **`_hex_val`, `_is_ws`, `_hex_ch`, `_wr_le16`, `write_i64`, `_write_all`:** candidates for shared internal helpers.

### G7 Binary Size Budgets (Current Policy)

Policy since `v0.9.29` (updated in `v0.9.107`): **faster generated code > minimal compiler binary**, enforced with a mandatory **`>= 16 KB` headroom rule** in `scripts/check_golden.sh`:
- `build/stratac`: budget **`<= 800 KB`** (checked-in `bin/linux/stratac` seed = **`673,080 B` / `658 KB`**; `bin/win/stratac.exe` = **`709,632 B` / `693 KB`**).
- `build/strata`: budget **`<= 368 KB`** (`bin/linux/strata` = `285,240 B` / `279 KB`).
- `build/strata-pkg`: budget **`<= 344 KB`** (`bin/linux/strata-pkg` = `246,944 B` / `242 KB`).

**Recommended next refactor wave:**
1. Split `try_emit_simd_intrinsic()` (`1,452 L`) into per-intrinsic dispatch helpers and extract argument packing out of `emit_call()` (`364 / 365 L`).
2. Split `tools/strata_pkg.core` (`2,760 / 2,760 L`) and `tools/strata_cli.core` (`4,835 / 4,900 L`) before adding new CLI/package features.
3. Implement compile-time leak checking for `@must_close` (extending the `75_analysis.core` pattern used for arena lifetime and `E2011` effect contracts).
4. Extend G6 raw-byte-clone detection to `std/`.

---

## 4. Verification Matrix (Honest Status)

| Check | Status | Notes |
|---|---|---|
| `scripts/check_golden.sh` (G1–G9) | **CI / Linux `x86_64` verified** | Zero Python in runtime/CI (G1), static zero-`libc` + strict W^X on all 15 binaries (G2), G3 `72` modules, G5 ratchets, G7 `800K/368K/344K`, G8/G9. |
| `make bootstrap` fixed point | **CI / Linux `x86_64` verified** | Bit-identical self-hosting fixed point (`cmp -s`), plus cross-compiled `bin/win/*.exe` via `make win-toolchain`. |
| `libstrata_native.so` & `libstrata_vulkan.so` ELF/PIC audit | **Verified** | `ET_DYN`, `64 KB` align, `DF_BIND_NOW`, zero `libc`/TEXTREL, NDK LP64 callback offsets, `VK_ERROR_OUT_OF_DATE_KHR` / `VK_SUBOPTIMAL_KHR` constants. |
| SPIR-V 1.3 shaders & PTX 7.0 kernels | **Verified (CI + Kaggle T4)** | `spirv-val` + Lavapipe in CI; CUDA PTX 7.0 (`std.cuda`, FlashAttention-2, CUDA Graphs) verified numerically & benchmarked on NVIDIA Tesla T4 (`benchmark_log.jsonl`). |
| `linux-arm64` & `android-arm64` `ADRP + ADD` output | **Decoder / CI-only** | Verified via ELF decoder; no `qemu-aarch64` or physical ARM64 Linux runner in CI yet. |
| Windows `.bat` toolchain scripts (`strata.bat`, `scripts/*.bat`, `tests/*.bat`) | **Statically verified; live Win64 pending** | CRLF, label resolution, and zero-Python checks passed; needs live `cmd.exe` run on Windows `x86_64`. |
| `benchmarks/real/compare_external.py` (PyTorch warmup + `CUDAGraph`) | **Syntax/scope verified; T4 re-run pending** | Duplicate blocks removed and PyTorch training warmup + `CUDAGraph` parity added; re-run on Tesla T4 to refresh `README.md`. |
