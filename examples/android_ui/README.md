# Direct Android Connection (`NativeActivity`, zero Kotlin / Java / DEX / Gradle / NDK)

All Kotlin (`MainActivity.kt`) and Gradle (`*.gradle.kts`, `gradle.properties`) scaffolding has been removed. This example connects **directly** to Android's native windowing and input stack via **`android.app.NativeActivity` (`android:hasCode="false"`)** and a pure-STRATA-emitted **`ET_DYN` shared library (`libstrata_native.so`)**.

## Architecture

- **No Kotlin, no Java, no `classes.dex`, no Gradle, no NDK, no C, no `libc.so`, no `pthread`, no pipes, no `Bitmap`/`Canvas` copies.**
- `AndroidManifest.xml` declares `android:hasCode="false"`, `android:name="android.app.NativeActivity"`, and `android.app.lib_name="strata_native"` (`android:extractNativeLibs="false"` with 64 KB `PT_LOAD` alignment — ready for Android 15/16+ 16 KB pages).
- `native_bridge.core` is a pure-STRATA generator emitting an `EM_AARCH64` (`183`) `ET_DYN` ELF64 shared library:
  - **`PT_LOAD R-X` (`0x00000`)**: ELF64 header, 6 Phdrs, `.note.android.ident` (API 24), and **100% PC-relative PIC AArch64 code** (`adr`/`adrp`, zero `DT_TEXTREL`).
  - **`PT_LOAD R--` (`0x10000`)**: `.dynstr`, `.dynsym`, SysV `.hash`, and `.rela.dyn` (`R_AARCH64_GLOB_DAT`).
  - **`PT_LOAD RW-` (`0x20000`)**: `.dynamic` (`DT_NEEDED: libandroid.so`, `DF_BIND_NOW`), `.got` (13 slots), and `.bss`.
- **Direct Android ABI callbacks** (wired in exported `ANativeActivity_onCreate` at verified LP64 `ANativeActivityCallbacks` offsets: `0x08` `onResume`, `0x18` `onPause`, `0x28` `onDestroy` in Vulkan mode, plus `0x38`, `0x48`, `0x50`, `0x58`, `0x60` in both backends):
  - Shared ELF64/SysV `.hash`/PIC emitter lives in **`elf_a64_pic.core`** (zero duplicated helpers between `native_bridge.core` and `native_vulkan.core`).
  - **Zero-copy rendering**: `ANativeWindow_setBuffersGeometry(window, 0, 0, 1)` → `ANativeWindow_lock` → direct RGBA8888 writes into SurfaceFlinger's `buf.bits` (honoring `buf.stride`) → `ANativeWindow_unlockAndPost`.
  - **Zero-thread touch input**: `ALooper_forThread()` + `AInputQueue_attachLooper` delivers motion events directly on the Android main UI looper (`AInputQueue_getEvent`, `AInputQueue_preDispatchEvent`, `AInputEvent_getType`, `AMotionEvent_getAction`, `AMotionEvent_getX`/`getY`, `AInputQueue_finishEvent`), repainting synchronously on touch.

## Build & Verify

```bash
# CPU zero-copy ANativeWindow prototype -> build/libstrata_native.so:
./examples/android_ui/build_app.sh

# GPU hardware-accelerated Vulkan + SPIR-V 1.3 SDF + AChoreographer VSync -> build/libstrata_vulkan.so:
./examples/android_ui/build_app.sh --vulkan

# Package & sign zero-Gradle / zero-DEX APK (requires Android SDK build-tools):
ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar" ./examples/android_ui/build_app.sh --vulkan
adb install -r build/strata_vulkan.apk
```

### GPU Prototype (`native_vulkan.core` → `build/libstrata_vulkan.so`)

- Zero GLSL, zero `glslc`, zero C, zero NDK, zero Kotlin, zero Java, zero Gradle, zero `libc.so`, zero `DT_TEXTREL`.
- Calls `std/spirv.core` (`emit_ui_batch_vert` + `emit_ui_batch_frag`) **at build time** and embeds the live SPIR-V 1.3 graphics shader binaries directly inside `PT_LOAD R--`:
  - **Vertex shader (`1744` B)**: instanced 6-widget SSBO (`64 B`/widget) quad generator (`TRIANGLE_STRIP`, 0 VBO).
  - **Fragment shader (`2340` B)**: alpha-blended anti-aliased SDF rounded rectangles with borders and 1 px AA reacting to touch and hardware VSync.
- Links `libandroid.so` + `libvulkan.so` (`DF_BIND_NOW`), resolves `VK_KHR_android_surface` / `VK_KHR_swapchain` dynamically (queue family, surface format, `currentExtent`, `currentTransform`, `minImageCount` clamp, `OUT_OF_DATE`/`SUBOPTIMAL` rebuild with `B_SUBOPT` semaphore safety), double-buffers 2 frames-in-flight, guards single-flight VSync (`B_VSYNC_ARMED`), and zeroes scratch buffers safely with post-index `STP xzr, xzr, [x10], #16` (`0xA8817D5F`).
- Full reference & review findings: [docs/ANDROID_VULKAN.md](../../docs/ANDROID_VULKAN.md) and [docs/CODE_REVIEW.md](../../docs/CODE_REVIEW.md). CI validation (`spirv-val`, Lavapipe `--vulkan`, `zipalign -c -P 16 4`, `apksigner`) lives in `.github/workflows/android-vulkan.yml`.

*(Headless / Termux binaries still require no APK at all: use `scripts/android_build.sh` for static zero-libc `android-arm64` ELF64 executables.)*

## What Is Verified vs. Next Compiler Step

- **Verified here:** Both `libstrata_native.so` and `libstrata_vulkan.so` emit a 12-entry ELF64 section header table (`.text`, `.note.android.ident`, `.dynstr`, `.dynsym`, `.hash`, `.rela.dyn`, `.rodata`, `.dynamic`, `.got`, `.bss`, `.shstrtab`) required by Android 7+ Bionic `linker64` (`e_shnum > 0`, `e_shentsize == 64`, `e_shstrndx != 0`, 8-byte-aligned `e_shoff`, `SHT_DYNAMIC` matching `PT_DYNAMIC` with `sh_link -> .dynstr`), pass `readelf -h -lW -SW -rW --use-dynamic --dyn-syms` with zero errors (`ET_DYN`, `EM_AARCH64`, strict W^X, `0x10000` align, `PT_GNU_STACK RW`, `PT_NOTE API 24`, zero `PT_INTERP`, zero `TEXTREL`, zero `libc.so`, `DF_BIND_NOW`, exported `ANativeActivity_onCreate` with real `st_size`), and pass AArch64 instruction/ABI checks.
- **Not yet run in this sandbox:** `aapt2`/`zipalign`/`apksigner` APK packaging and execution on a physical Android device (SDK build-tools and `adb` device are not installed here). Earlier APKs emitted `e_shoff=0, e_shnum=0, e_shstrndx=0`, which Bionic `linker64` rejects unconditionally (`"has no section headers"` / `DL_ERROR_AFTER(26, ...)` for `e_shstrndx == 0`); rebuild and re-test the APK on device after this fix.
- **Done in `compiler/src/`:** `compiler/src/78_arm64_enc.core` `a64_emit_addr_reloc()` / `a64_patch_addr_reloc(pos, addr, hdr_sz)` now emits 2-instruction PC-relative **`ADRP + ADD` (`8 B`)** with zero absolute `0x400000` references in `.text` (`build/stratac` is currently `592 664` B / `593 920` B under G7 `580K`).
- **Next step to compile arbitrary `app.core` directly into `ET_DYN` inside `stratac`:** emit `PT_DYNAMIC`, `.dynsym`, SysV `.hash`, and `.got` in `compiler/src/81_arm64_stmt.core`.
- `app.core` remains in this directory as the standalone desktop-testable `SUI1` software UI core (with zero Kotlin/Gradle host attached).
