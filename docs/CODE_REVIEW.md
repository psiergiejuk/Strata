# STRATA Code Review, Bug Hunt & Technical Debt Audit

Snapshot reviewed: `origin/main` **`d3ffa369e522b058f68d7408f87731c9d75e4079`** (`2026-12-23`), with P0/P1 fixes applied in the follow-up review patch.

---

## 1. Bugs Found & Fixed in This Review

### P0 — Critical (real-device crash / silent CI blind spot)

| ID | Location | Defect | Fix Applied |
|---|---|---|---|
| **BUG-1** | `examples/android_ui/native_vulkan.core` (`off_on_create`) | **Shifted `ANativeActivityCallbacks` offsets** on `arm64-v8a`: `onResume` was written to `0x18` (actually `onPause`), `onPause` to `0x28` (actually `onDestroy`), and `onDestroy` to `0x30` (actually `onWindowFocusChanged` — destroying the Vulkan surface on every focus loss, shade pull, or keyboard popup!). | Corrected to exact NDK LP64 offsets: `onResume=0x08`, `onPause=0x18`, `onDestroy=0x28` (confirmed against `frameworks/native/include/android/native_activity.h`). |
| **BUG-2** | `.github/workflows/android-vulkan.yml` (`android-apk-16k` & `spirv-and-lavapipe`) | Two silent CI skips: (a) workflow checked `build/strata_ui.apk` / `build/strata_ui_vulkan.apk` behind `if test -f`, whereas `build_app.sh` writes **`build/strata_native.apk`** and **`build/strata_vulkan.apk`**; (b) `test_vulkan.core` ran **without `--vulkan`**, silently printing `SKIP vulkan runtime unavailable` and exiting `0` instead of exercising Lavapipe! Also `zip` wasn't explicitly installed. | Check exact filenames `build/strata_native.apk` / `build/strata_vulkan.apk` with mandatory `test -f`, install `zip`, pass `--vulkan` to `strata test`, and fail if `SKIP vulkan runtime unavailable` appears. |
| **BUG-3** | `examples/android_ui/native_vulkan.core` (`emit_vk_swapchain`) | Hardcoded `minImageCount = 2` (violates **`VUID-VkSwapchainCreateInfoKHR-minImageCount-01271`** on triple-buffered Android GPUs where `caps.minImageCount == 3`), and no zero-extent guard (`VUID-VkSwapchainCreateInfoKHR-imageExtent-01689`). | Guard `width == 0 || height == 0`; clamp `minImageCount` to `[max(2, caps.minImageCount), min(4, caps.maxImageCount or 4)]`. |
| **BUG-4** | `examples/android_ui/native_vulkan.core` (`emit_vk_render`) | `vkAcquireNextImageKHR` treated `VK_SUBOPTIMAL_KHR` (`1000001003`) as a fatal skip instead of consuming the signaled acquire semaphore and rebuilding the swapchain. | Added `B_SUBOPT` (`0x0A4`): `OUT_OF_DATE` recreates immediately; `SUBOPTIMAL` sets `B_SUBOPT = 1`, completes the frame to consume `sem_acq`, and recreates immediately after present. |
| **BUG-5** | `examples/android_ui/native_vulkan.core` (`off_vsync`, `off_res`, `off_wc`, `off_des`, `off_wd`) | Both `off_wc` and `off_res` unconditionally called `AChoreographer_postFrameCallback`, spawning **duplicate concurrent VSync loops**; `off_wc` didn't clear `B_PAUSED`; `off_des`/`off_wd` didn't check `B_INST != 0` before calling `vkDestroySurfaceKHR`. | Added `B_VSYNC_ARMED` (`0x17C`) single-flight guard across `off_vsync`/`off_res`/`off_wc`, clear `B_PAUSED` in `off_wc`, and guard `B_INST != 0` before `vkDestroySurfaceKHR`. |
| **BUG-6** | `examples/android_ui/native_vulkan.core` (`emit_vk_render`, 4 lines) | **Wrong `VkResult` hex constants (off by `992` = `0x3E0` since Patch 01!):** `0xC46535F4` (`-1000000012`) instead of `0xC4653214` (`-1000001004` = `VK_ERROR_OUT_OF_DATE_KHR`), and `0x3B9ACA0B` (`1000000011`) instead of `0x3B9ACDEB` (`1000001003` = `VK_SUBOPTIMAL_KHR`). Screen rotation / resize would **never** trigger swapchain recreation on real Android devices! | Replaced both pairs at acquire and present sites with `0xC4653214` and `0x3B9ACDEB` (verified via Python two's-complement & ELF instruction scan). |

*(Earlier P0 fix already merged in `d3ffa36`: `zero_scr(624)` signed 7-bit `imm7` wrap in `native_vulkan.core`, replaced with post-index `STP xzr, xzr, [x10], #16` = `0xA8817D5F`.)*

### P1 — Dead Code & Documentation Drift (Fixed)

- `compiler/src/80_arm64.core:10-16` — removed dead duplicate `if rw_off >= 1000000000` branch (both arms emitted identical `a64_emit_addr_reloc(rd, rw_off, 1)`).
- `std/spirv.core:1-20` — updated docstring to document all 6 shaders (2 compute + 4 graphics) and note reserved widget slots `14..15` (`shadow_px`, `flags`).
- `README.md` & `AGENTS.md` — corrected stdlib module count from stale **`40`** to actual **`54`** (`ls std/*.core | wc -l` == `strata features` == `54`) and linked `docs/ANDROID.md`, `docs/ANDROID_VULKAN.md`, and `docs/CODE_REVIEW.md`.
- `examples/android_ui/README.md` & `docs/ANDROID.md` — updated stale `frag=1840 B` → `2064 B`, `pad` → `time`, marked `ADRP + ADD` as completed, and documented the `ANativeActivityCallbacks` fix.

---

## 2. Open Gaps & Risks (Not Yet Fixed)

| Priority | Area | Description |
|---|---|---|
| **P1** | `native_vulkan.core` (`off_des`) | `onDestroy` destroys swapchain/views/framebuffers/surface, **not** `VkPipeline`, `VkPipelineLayout`, `VkRenderPass`, `VkCommandPool`, `VkSemaphore[2]`, `VkFence[2]`, `VkDevice`, or `VkInstance` (keeps `B_INIT = 1` in `.bss`). Acceptable for single-activity reuse, but leaks handles if the Activity is destroyed/recreated with a different GPU or driver state. |
| **P1** | `native_vulkan.core` (`oldSwapchain`) | Swapchain recreation destroys the old swapchain with `vkDeviceWaitIdle` instead of passing `oldSwapchain` directly. Simpler and safe on mobile tile GPUs, but introduces a brief stall on rotation. |
| **P1** | `std/spirv.core` (`emit_ui_batch_frag`) | Caller must ensure `radius <= min(half_w, half_h)`; shader does not clamp `radius`, and widget slots `14` (`shadow_px`) / `15` (`flags`) are reserved without implementation yet. |
| **P2** | `examples/android_ui/native_vulkan.core` | Instanced SDF batching shaders (`emit_ui_batch_vert` / `emit_ui_batch_frag`) are tested via VM/unit assertions but not yet wired to a Vulkan SSBO descriptor set & `vkCmdDraw(cmd, 4, count, 0, 0)` loop. |
| **P2** | `compiler/src/81_arm64_stmt.core` | `ADRP + ADD` relocations are shipped (zero `0x400000` absolute refs in `.text`), but emitting full `ET_DYN` shared libraries (`PT_DYNAMIC`, `.got`, `.dynsym`, SysV `.hash`) from arbitrary `.core` code is still unimplemented. |
| **P2** | `examples/android_ui/build_app.sh` | Does not verify `zip` / `keytool` availability before entering the APK packaging branch (CI now explicitly installs `zip`). Also `native_bridge.core` has no `onPause`/`onResume` hooks or `B_WINDOW != 0` guard in `off_win_redraw` beyond `ANativeWindow_lock`. |
| **P2** | `examples/android_ui/native_vulkan.core` | `off_render` assumes `VK_COMPOSITE_ALPHA_OPAQUE_BIT_KHR` (1) or `INHERIT` (8) is set; devices supporting only `PRE_MULTIPLIED` (2) or `POST_MULTIPLIED` (4) are not tested. Also `emit_vk_pick_q_and_fmt` ignores `presentModes` and always picks `VK_PRESENT_MODE_FIFO_KHR` (2, guaranteed mandatory by Vulkan spec). |
| **P2** | `docs/STDLIB_REFERENCE.md` | **14 `std/*.core` modules are undocumented** in `STDLIB_REFERENCE.md`: `audio`, `bits`, `cli`, `compress`, `csv`, `http`, `image`, `ini`, `png`, `rand`, `sort`, `uuid`, `vec`, `xml` (only `40` of `54` modules covered; `49` total `##`/`###` headings). |

---

## 3. Anti-Monster & Duplication Audit (`d3ffa36`, 67,927 `.core` lines)

All files and functions currently pass `scripts/check_golden.sh` **G5**, because legacy monoliths are grandfathered under strict ratchets:

### Largest Files (near ratchet ceilings)

| Lines | File | Ratchet Headroom / Notes |
|---:|---|---|
| **4,797** | `tools/strata_cli.core` | **Only 3 lines under 4,800 L limit** (`top=154 L` executable) |
| **4,618** | `compiler/src/40_stmt_fn.core` | **Only 2 lines under 4,620 L limit** |
| **2,826** | `compiler/src/30_symbols_expr.core` | **Only 24 lines under 2,850 L limit** |
| **2,698** | `std/tensor.core` | Largest stdlib module |
| **2,681** | `tools/strata_pkg.core` | `top=76 L` |
| **1,721** | `std/ui.core` | `top=71 L` |
| **1,502** | `compiler/src/60_repl.core` | REPL v3 |
| **1,465** | `compiler/src/35_simd_kernels.core` | Single 1,455 L function |
| **1,445** | `std/image.core` | Under 1,500 L |
| **1,407** | `std/re.core` | Under 1,500 L |

### Largest Functions (primary refactor targets)

| Lines | Location | Function |
|---:|---|---|
| **1,455** | `compiler/src/35_simd_kernels.core:11` | `try_emit_simd_intrinsic()` |
| **1,253** | `compiler/src/30_symbols_expr.core:1162` | `parse_primary()` |
| **1,187** | `compiler/src/40_stmt_fn.core:2948` | `parse_stmt()` |
| **325** | `tools/strata_pkg.core:1317` | `_cmd_pkg()` |
| **307** | `compiler/src/20_lexer.core:183` | `lex_range()` |
| **301** | `tools/strata_pkg.core:2189` | `_sync_or_update()` |
| **295** | `compiler/src/40_stmt_fn.core:2507` | `parse_fn()` |
| **292** | `compiler/src/80_arm64.core:169` | `a64_parse_atom()` |
| **279** | `std/tensor.core:1230` | `backward()` |
| **273** | `compiler/src/40_stmt_fn.core:1085` | `parse_for()` |

### Cross-File Helper Duplication (outside `tests/`)

- **`_wr8` (7 files):** `std/audio.core`, `std/fmt.core`, `std/image.core`, `std/png.core`, `std/re.core`, etc.
- **`_rd8` (5 files) + `_rd_u8` (3 files):** `std/audio.core`, `std/fmt.core`, `std/image.core`, `std/png.core`, `std/spkg.core`, `std/net.core`, `std/sha256.core`, `std/vulkan.core` (unlike `tools/`, `std/` is not yet checked by G6).
- **`_puts` (5 `tools/` files) & `_cstr_eq` (4 `tools/` files):** candidates to hoist into `tools/strata_common.core`.
- **`_hex_val` (4 files), `_is_ws` (4 files), `_hex_ch` (3 files), `_wr_le16` (3 files), `write_i64` (3 files), `_write_all` (3 files):** candidates for shared internal helpers.
- *(False positive ruled out: `getpid` in `std/os.core:5,15` is cleanly gated by `@target(linux)` vs `@target(windows)`.)*

### G7 Binary Size Headroom

- `build/stratac`: **`592,664 / 593,920 B`** (**`1,256 B` remaining**, `99.8%` of `580 KB` ceiling; `80_arm64.core` cleanup saved `81 B`).
- `build/strata`: `286,064 B` (`<= 320 KB`).
- `build/strata-pkg`: `267,600 B` (`<= 300 KB`).

**Recommended next refactor wave:** split `try_emit_simd_intrinsic()`, `parse_primary()`, and `parse_stmt()` into dispatch helpers; hoist `_puts`/`_cstr_eq` into `tools/strata_common.core`; extend G6 raw-byte-clone detection to `std/`; add the 14 missing module sections to `docs/STDLIB_REFERENCE.md`.

---

## 4. Verification Matrix (Honest Status)

| Check | Status | Notes |
|---|---|---|
| `scripts/check_golden.sh` (G1–G8) | **Verified locally** | 8/8 PASS (zero Python in repo/CI, W^X, G3 54 modules, G5/G7/G8). |
| `make bootstrap` 3-stage fixed point | **Verified locally** | `cmp build/stratac1 build/stratac.tmp` byte-identical after `80_arm64.core` cleanup. |
| `libstrata_native.so` & `libstrata_vulkan.so` ELF/PIC audit | **Verified locally** | `readelf` (`ET_DYN`, `64 KB` align, `DF_BIND_NOW`, zero `libc`/TEXTREL), callback offsets `0x08`/`0x18`/`0x28`/`0x38`/`0x48`/`0x50`/`0x58`/`0x60` (0 stores to `0x30`), `0xA8817D5F` (`135x`, `0` bad `STP`), `minImageCount` clamp `cmp w10, #2/#4/w11`, `0xC4653214`/`0x3B9ACDEB` (`OUT_OF_DATE`/`SUBOPTIMAL`). |
| SPIR-V 1.3 shaders (`ui_vert`, `ui_sdf_frag`, `ui_batch_vert`, `ui_batch_frag`) | **Verified via Python VM** | Header/word-count/`Sin`/`Flat`/SSBO/AA pixel tests pass; `spirv-val` runs in GitHub Actions CI. |
| `linux-arm64` & `android-arm64` `ADRP + ADD` output | **Verified via Python ELF decoder** | `movk40=0`, 4/4 exact PC-relative `ADRP+ADD` pairs; no `qemu-aarch64` in sandbox. |
| Physical Android GPU / `aapt2` / `zipalign` / `apksigner` / Lavapipe | **CI-only (not in sandbox)** | Wired in `.github/workflows/android-vulkan.yml` (now passing `--vulkan` and checking exact APK filenames). |
