# Direct Android Connection (`NativeActivity`, zero Kotlin / Java / DEX / Gradle / NDK)

All Kotlin (`MainActivity.kt`) and Gradle (`*.gradle.kts`, `gradle.properties`) scaffolding has been removed. This example connects **directly** to Android's native windowing and input stack via **`android.app.NativeActivity` (`android:hasCode="false"`)** and a pure-STRATA-emitted **`ET_DYN` shared library (`libstrata_native.so`)**.

## Architecture

- **No Kotlin, no Java, no `classes.dex`, no Gradle, no NDK, no C, no `libc.so`, no `pthread`, no pipes, no `Bitmap`/`Canvas` copies.**
- `AndroidManifest.xml` declares `android:hasCode="false"`, `android:name="android.app.NativeActivity"`, and `android.app.lib_name="strata_native"` (`android:extractNativeLibs="false"` with 64 KB `PT_LOAD` alignment — ready for Android 15/16+ 16 KB pages).
- `native_bridge.core` is a pure-STRATA generator emitting an `EM_AARCH64` (`183`) `ET_DYN` ELF64 shared library:
  - **`PT_LOAD R-X` (`0x00000`)**: ELF64 header, 6 Phdrs, `.note.android.ident` (API 24), and **100% PC-relative PIC AArch64 code** (`adr`/`adrp`, zero `DT_TEXTREL`).
  - **`PT_LOAD R--` (`0x10000`)**: `.dynstr`, `.dynsym`, SysV `.hash`, and `.rela.dyn` (`R_AARCH64_GLOB_DAT`).
  - **`PT_LOAD RW-` (`0x20000`)**: `.dynamic` (`DT_NEEDED: libandroid.so`, `DF_BIND_NOW`), `.got` (13 slots), and `.bss`.
- **Direct Android ABI callbacks** (wired in exported `ANativeActivity_onCreate` at `activity->callbacks` offsets `0x38`, `0x48`, `0x50`, `0x58`, `0x60`):
  - **Zero-copy rendering**: `ANativeWindow_setBuffersGeometry(window, 0, 0, 1)` → `ANativeWindow_lock` → direct RGBA8888 writes into SurfaceFlinger's `buf.bits` (honoring `buf.stride`) → `ANativeWindow_unlockAndPost`.
  - **Zero-thread touch input**: `ALooper_forThread()` + `AInputQueue_attachLooper` delivers motion events directly on the Android main UI looper (`AInputQueue_getEvent`, `AInputQueue_preDispatchEvent`, `AInputEvent_getType`, `AMotionEvent_getAction`, `AMotionEvent_getX`/`getY`, `AInputQueue_finishEvent`), repainting synchronously on touch.

## Build & Verify

```bash
# Build & verify libstrata_native.so (zero Android SDK required):
./examples/android_ui/build_app.sh

# Package & sign zero-Gradle / zero-DEX APK (requires Android SDK build-tools):
ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar" ./examples/android_ui/build_app.sh
adb install -r build/strata-native.apk
```

*(Headless / Termux binaries still require no APK at all: use `scripts/android_build.sh` for static zero-libc `android-arm64` ELF64 executables.)*

## What Is Verified vs. Next Compiler Step

- **Verified here:** `libstrata_native.so` passes `readelf` (`ET_DYN`, `EM_AARCH64`, strict W^X, `0x10000` align, `PT_GNU_STACK RW`, `PT_NOTE API 24`, zero `PT_INTERP`, zero `TEXTREL`, zero `libc.so`, `DF_BIND_NOW`, `DT_NEEDED: libandroid.so`, exported `ANativeActivity_onCreate`) and AArch64 instruction/ABI checks.
- **Not yet run in this sandbox:** `aapt2`/`zipalign`/`apksigner` APK packaging and execution on a physical Android device (SDK build-tools and `adb` device are not installed here).
- **Next step to compile arbitrary `app.core` directly into `ET_DYN` inside `stratac`:** switch `compiler/src/78_arm64_enc.core` `a64_patch_addr_reloc()` from absolute `movz/movk` (anchored at `0x400000`) to PC-relative `adrp/add` and emit `PT_DYNAMIC` + `.got` in `81_arm64_stmt.core` (after freeing headroom under the `580K` G7 budget for `build/stratac`, currently `592 743` B / `593 920` B).
- `app.core` remains in this directory as the standalone desktop-testable `SUI1` software UI core (with zero Kotlin/Gradle host attached).
