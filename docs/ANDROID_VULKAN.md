# Android NativeActivity: CPU & Hardware Vulkan SDF (`arm64-v8a`)

STRATA ships a **zero-Kotlin, zero-Java, zero-DEX, zero-Gradle, zero-NDK, zero-C, zero-GLSL** Android `NativeActivity` stack in [`examples/android_ui/`](../examples/android_ui/) that emits `ET_DYN` `EM_AARCH64` (`183`) shared libraries directly from `.core` source.

For static zero-libc CLI binaries (`Termux` / `adb shell`), see [ANDROID.md](ANDROID.md).

## Module Layout

| File | Role |
|---|---|
| `examples/android_ui/elf_a64_pic.core` | Shared pure-STRATA AArch64 PIC assembler + ELF64 `ET_DYN` writer (12-entry section header table incl. `.shstrtab` & `SHT_DYNAMIC == PT_DYNAMIC` for Android 7+ Bionic `linker64`, SysV `.hash`, `.dynsym`, `.rela.dyn` `R_AARCH64_GLOB_DAT`, `.note.android.ident` API 24, `PT_GNU_STACK RW`, 64 KB `PT_LOAD` alignment, `DF_BIND_NOW`). |
| `examples/android_ui/native_bridge.core` | CPU zero-copy `ANativeWindow` backend → `build/libstrata_native.so` (`13` `libandroid.so` imports, zero `libc`). |
| `examples/android_ui/native_vulkan.core` | Hardware Vulkan 1.1 + `AChoreographer` VSync + embedded SPIR-V 1.3 **instanced SSBO 2D batching** (`emit_ui_batch_vert`/`frag`, 6 alpha-blended SDF widgets in 1 draw call, 0 VBO, `TRIANGLE_STRIP`) → `build/libstrata_vulkan.so` (`libandroid.so` + `libvulkan.so`, zero `libc`). |
| `examples/android_ui/build_app.sh` | Builds and verifies `.so` outputs with `readelf`, and optionally packages/signs 16 KB page-aligned APKs (`aapt2` + `zip -0` + `zipalign -P 16` + `apksigner`). |
| `examples/android_ui/android/app/src/main/AndroidManifest.xml` | `android:hasCode="false"`, `android:extractNativeLibs="false"`, `minSdk=24`, `targetSdk=35`. |
| `examples/android_ui/app.core` | Standalone desktop-testable `SUI1` software UI core. |

## Build & Package

```bash
# CPU zero-copy ANativeWindow library -> build/libstrata_native.so
./examples/android_ui/build_app.sh

# GPU Vulkan 1.1 + SPIR-V 1.3 SDF + VSync -> build/libstrata_vulkan.so
./examples/android_ui/build_app.sh --vulkan

# Package & sign 16 KB page-aligned APK (requires Android SDK build-tools + zip + keytool)
ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar" ./examples/android_ui/build_app.sh --vulkan
adb install -r build/strata_vulkan.apk
```

## ELF64 `ET_DYN` Layout (Both `.so` Backends)

- **`PT_LOAD R-X` (`0x00000`)**: ELF64 header, 6 Phdrs, `.note.android.ident` (API 24), and 100% PC-relative AArch64 PIC code (`adr`/`adrp`, zero `DT_TEXTREL`).
- **`PT_LOAD R--` (`0x10000`)**: `.dynstr`, `.dynsym`, SysV `.hash`, `.rela.dyn` (`R_AARCH64_GLOB_DAT`), and (in Vulkan mode) embedded SPIR-V 1.3 vertex + fragment modules.
- **`PT_LOAD RW-` (`0x20000`)**: `.dynamic` (`DF_BIND_NOW`, `DT_NEEDED`), `.got`, and `.bss`.
- **64 KB (`0x10000`) `PT_LOAD` alignment**: satisfies legacy 4 KB devices and **Android 15/16+ mandatory 16 KB page size (`0x4000`)**.

## Verified `ANativeActivityCallbacks` ABI (`arm64-v8a`, LP64)

From Android NDK `include/android/native_activity.h`:

| Offset | Callback | `native_bridge.core` | `native_vulkan.core` |
|---:|---|---|---|
| `0x00` | `onStart` | — | — |
| `0x08` | `onResume` | — | `off_res` (clears `B_PAUSED`, arms VSync if unset) |
| `0x10` | `onSaveInstanceState` | — | — |
| `0x18` | `onPause` | — | `off_pau` (sets `B_PAUSED = 1`) |
| `0x20` | `onStop` | — | — |
| `0x28` | `onDestroy` | — | `off_des` (pauses, disarms VSync, calls `off_vk_dall` for full reverse-order Vulkan teardown + `B_INIT = 0`) |
| `0x30` | `onWindowFocusChanged` | — | — |
| `0x38` | `onNativeWindowCreated` | `off_win_created` | `off_wc` |
| `0x40` | `onNativeWindowResized` | — | — |
| `0x48` | `onNativeWindowRedrawNeeded` | `off_win_redraw` | `off_wr` |
| `0x50` | `onNativeWindowDestroyed` | `off_win_destroyed` | `off_wd` |
| `0x58` | `onInputQueueCreated` | `off_in_created` | `off_ic` |
| `0x60` | `onInputQueueDestroyed` | `off_in_destroyed` | `off_id` |

## Vulkan Runtime Design (`native_vulkan.core`)

- **Dynamic queue family & format selection** (`emit_vk_pick_q_and_fmt`): scans `vkGetPhysicalDeviceQueueFamilyProperties` for `VK_QUEUE_GRAPHICS_BIT | SurfaceSupportKHR` (`B_QF`) and picks `VK_FORMAT_R8G8B8A8_UNORM` (`37`) or `formats[0]` (`B_FMT`, `B_CSPACE`).
- **Swapchain hardening** (`emit_vk_swapchain`): uses `caps.currentExtent` when defined (else `ANativeWindow_getWidth/Height`), guards `(0, 0)` extent, clamps `minImageCount` to `[max(2, caps.minImageCount), min(4, caps.maxImageCount or 4)]`, preserves `caps.currentTransform`, and selects `OPAQUE` or `INHERIT` from `supportedCompositeAlpha`.
- **Double-buffered frames-in-flight (`2` slots)**: separate command buffers (`B_CMDBUF[2]`), acquire/render semaphores (`B_SEM_ACQ[2]`, `B_SEM_REN[2]`), and signaled-on-create fences (`B_FENCE[2]`).
- **`OUT_OF_DATE` / `SUBOPTIMAL` recovery**:
  - `vkAcquireNextImageKHR`: recreates immediately on `VK_ERROR_OUT_OF_DATE_KHR` (`-1000001004`), or marks `B_SUBOPT = 1` on `VK_SUBOPTIMAL_KHR` (`1000001003`) so the acquired semaphore is cleanly consumed before rebuilding after present.
  - `vkQueuePresentKHR`: recreates on `OUT_OF_DATE`, `SUBOPTIMAL`, or `B_SUBOPT != 0` without advancing `B_FRAME`.
- **Single-armed VSync loop (`B_VSYNC_ARMED`)**: `AChoreographer_postFrameCallback` is gated so `onNativeWindowCreated` + `onResume` cannot spawn duplicate callback chains; `frameTimeNanos` is converted to `f32` seconds at `B_TIME_S` and drives live triangle-wave animation in `emit_vk_fill_batch()` (bobbing coin emblem + breathing touch orb), touch coordinates live at `B_TOUCH_X` / `B_TOUCH_Y`, widget geometry scales proportionally to `min(W, H)`, and push constants are `8 B` (`[res_x, res_y]` at `B_PUSH`).
- **SSBO race-freedom & memory fallback**: `emit_vk_render()` waits on **both** in-flight fences (`vkWaitForFences(dev, 2, &B_FENCE, VK_TRUE, UINT64_MAX)`) **before** rewriting the shared `1024 B` SSBO; `emit_vk_init_ssbo()` prefers `HOST_VISIBLE | HOST_COHERENT` (`6`), falls back cleanly to `HOST_VISIBLE` (`2`) with `vkFlushMappedMemoryRanges` before submit (`B_MEM_COH = 0`), checks `vkBindBufferMemory` and every init `VkResult`, and records any failure in `B_INIT_ERR` (`0xB44`).
- **Full `onDestroy` teardown (`off_vk_dall`)**: destroys swapchain/views/framebuffers, fences, semaphores, command pool, pipeline, pipeline layout, render pass, unmaps & frees SSBO + memory + descriptor pool/layout, destroys `VkDevice`, `VkSurfaceKHR`, and `VkInstance` (each null-checked on both handle and proc pointer) and resets `B_INIT = 0`.
- **Scratch zeroing (`zero_scr`)**: uses post-index `STP xzr, xzr, [x10], #16` (`0xA8817D5F`) keeping `x9 = B_SCR` intact — avoids the signed 7-bit `imm7` wrap bug at `off >= 512`.

## `std.spirv` Graphics & Instanced UI Batching ABI

| Emitter | Stage | Size | Inputs / Push Constants / Descriptors |
|---|---|---:|---|
| `emit_ui_vert` | Vertex | `752 B` | 0 VBO, 3 verts (`gl_VertexIndex`, signed `i32`), `gl_PerVertex` block |
| `emit_ui_sdf_frag` | Fragment | `2064 B` | Push `32 B`: `[res_x, res_y, touch_x, touch_y, radius, half_sz, active, time]` (`hsz + active*10 + sin(time*3)*6`) |
| `emit_ui_batch_vert` | Vertex | `1744 B` | `TRIANGLE_STRIP`, 4 verts/widget, 0 VBO, `Flat` `v_inst` (`Location 1`), Push `8 B`: `[res_x, res_y]`, SSBO `set=0, binding=0` |
| `emit_ui_batch_frag` | Fragment | `2340 B` | SSBO `set=0, binding=0` (`NonWritable`, `16 × f32 = 64 B` / widget): `0..1:pos_xy`, `2..3:half_wh`, `4:radius`, `5:border_w`, `6..9:fill_rgba`, `10..13:border_rgba`, `14..15:reserved` |
| `emit_sprite_uv_vert` | Vertex | `2932 B` | `TRIANGLE_STRIP`, 4 verts/sprite, 0 VBO, Push `8 B`: `[res_x, res_y]`, SSBO `set=0, binding=0` (`64 B/sprite`): `0..1:pos_xy`, `2..3:half_wh`, `4..5:uv_min`, `6..7:uv_max`, `8..11:tint_rgba`, `12:angle_rad` (`Cos`/`Sin` rotated), `13:flags` (`bit0=flip_x`, `bit1=flip_y` via `OpConvertFToS`+`OpSelect`), `14:tex_slot`, `15:pad` |
| `emit_sprite_uv_frag` | Fragment | `540 B` | `set=0, binding=1` `OpTypeSampledImage` (2D), samples `v_uv` (`Location 0`) × `v_tint` (`Location 1`) → `Location 0` RGBA |

## ARM64 Compiler PIC Relocations

`compiler/src/78_arm64_enc.core` (`a64_emit_addr_reloc` / `a64_patch_addr_reloc(pos, addr, hdr_sz)`) emits **2-instruction PC-relative `ADRP + ADD` (`8 B`)** instead of 4-instruction absolute `movz + 3×movk` (`16 B`). Relocations are invariant to ASLR load base for `PT_LOAD` segments aligned to ≥ 4 KB (STRATA emits `64 KB`). Full arbitrary-program `ET_DYN` emission in `81_arm64_stmt.core` (`PT_DYNAMIC` / `.got`) remains a separate future step.

## CI Workflow (`.github/workflows/android-vulkan.yml`)

- **`spirv-and-lavapipe`**: bootstraps toolchain, builds both `.so` libraries, checks `ET_DYN` / `16 KB` `PT_LOAD` / `DT_NEEDED: libvulkan.so`, validates all 6 emitted SPIR-V 1.3 shaders (`ui_vert`, `ui_sdf_frag`, `ui_batch_vert`, `ui_batch_frag`, `sprite_uv_vert`, `sprite_uv_frag`) via `spirv-val --target-env vulkan1.1`, runs `./build/strata test --vulkan tests/std/test_vulkan.core` against Mesa Lavapipe (asserting zero `SKIP`), and runs `./scripts/check_golden.sh`.
- **`android-apk-16k`**: installs API 35 / build-tools `35.0.0` + `zip`, builds `build/strata_native.apk` and `build/strata_vulkan.apk`, and strictly asserts `zipalign -c -P 16 4` and `apksigner verify`.

## Known Limitations & Honest Status

- **Device-level execution**: `libstrata_native.so` and `libstrata_vulkan.so` have been audited structurally (`readelf`, SysV `.hash`, `.got`, `BL` prologs, AArch64 encodings, Python SPIR-V 1.3 VM) — they have **not yet been run on a physical Android GPU** or through `spirv-val` / `aapt2` / `apksigner` inside this sandbox (those tools are absent here and wired into GitHub Actions CI).
- **Full `onDestroy` teardown**: **resolved** — `off_vk_dall` performs full reverse-order null-checked destruction of all Vulkan handles (including `VkDevice`, `VkSurfaceKHR`, and `VkInstance`) and resets `B_INIT = 0`.
- **Instanced batching integration**: `emit_ui_batch_vert` / `emit_ui_batch_frag` are **now wired directly into `native_vulkan.core`** — rendering 6 alpha-blended rounded SDF widgets/sprites (viewport-scaled to `min(W, H)`, animated via `B_TIME_S`) in **one `vkCmdDraw(4, 6, 0, 0)` call** with zero VBO, `TRIANGLE_STRIP` topology, and a race-free mapped `HOST_VISIBLE` (`HOST_COHERENT` preferred, `vkFlushMappedMemoryRanges` fallback) `1024 B` SSBO.
- **Textured sprite shaders (`std.spirv`)**: `emit_sprite_uv_vert` (`2932 B`, with `flip_x`/`flip_y` `flags` wired) and `emit_sprite_uv_frag` (`540 B`) are emitted and structurally verified (`OpTypeImage 2D`, `OpTypeSampledImage`, `OpImageSampleImplicitLod`, `set=0 binding=0` 64 B SSBO with `angle_rad` rotation + `set=0 binding=1` combined image sampler), ready to be bound to a texture atlas pipeline (`tex_slot` binding array remains future work).
