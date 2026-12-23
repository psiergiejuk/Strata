# STRATA Android UI Skeleton (`SUI1` Framebuffer/Touch Host)

Minimal, **zero-NDK, zero-JNI, zero-libc** Android app skeleton where a pure-STRATA `android-arm64` binary renders pixels and handles touch events while a thin ~160-line Kotlin `SurfaceView` host only blits the framebuffer and forwards touch events.

## Why `jniLibs/arm64-v8a/libstrata_app.so`?

On Android 10–16 (API 29+, `targetSdk >= 29`), SELinux blocks `execve()` from an app's writable `filesDir`. Packaging the static zero-libc `android-arm64` executable as **`jniLibs/arm64-v8a/libstrata_app.so`** with `useLegacyPackaging = true` and `android:extractNativeLibs="true"` causes Android to extract it read-only with `0755` into `applicationInfo.nativeLibraryDir`, where `ProcessBuilder` can execute it cleanly without root or JNI. Because STRATA emits `0x10000` (64 KB) `PT_LOAD` alignment, it also satisfies Android 15/16+ 16 KB page-size alignment.

## `SUI1` Binary Wire Protocol (`stdin`/`stdout`)

### Host → STRATA (`stdin`, 16 bytes little-endian per event)
| Offset | Type | Field | Values |
|-------:|------|-------|--------|
| 0 | `i32` | `type` | `1=INIT/RESIZE`, `2=DOWN`, `3=MOVE`, `4=UP`, `5=KEY`, `6=TICK`, `9=QUIT` |
| 4 | `i32` | `a` | `x` / `width` / `keycode` / `dt_ms` |
| 8 | `i32` | `b` | `y` / `height` / `mods` |
| 12 | `i32` | `c` | reserved (`0`) |

### STRATA → Host (`stdout`)
| Offset | Size | Field | Notes |
|-------:|-----:|-------|-------|
| 0 | 4 B | magic | `"SUI1"` (`0x53 0x55 0x49 0x31`) |
| 4 | 4 B | `width` | `u32` LE (`320` in demo) |
| 8 | 4 B | `height` | `u32` LE (`240` in demo) |
| 12 | 4 B | `flags` | `u32` LE (`0`) |
| 16 | `w*h*4` B | `pixels` | Row-major **`RGBA8888`** bytes `[R, G, B, 0xFF]` (matches `Bitmap.Config.ARGB_8888` `copyPixelsFromBuffer` with zero channel swapping) |

## Build & Install

1. Cross-compile & verify `app.core` into `jniLibs/arm64-v8a/libstrata_app.so` (from Linux `x86_64`):
   ```bash
   ./examples/android_ui/build_app.sh
   ```
2. Open `examples/android_ui/android/` in Android Studio (or run Gradle with Android SDK 35 + JDK 17):
   ```bash
   cd examples/android_ui/android
   ./gradlew assembleDebug
   adb install -r app/build/outputs/apk/debug/app-debug.apk
   ```
   *(Gradle wrapper JAR is intentionally not checked into this repo — Android Studio generates it automatically, or run `gradle wrapper` locally.)*

## Local Smoke Test (Linux `x86_64`)

You can verify `app.core` on desktop without an Android phone by piping `INIT`/`DOWN`/`UP`/`QUIT` events and checking the emitted `SUI1` frames (exact `320*240*4 + 16 = 307216` bytes per frame).
