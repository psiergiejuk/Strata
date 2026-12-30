# Building STRATA for Android (`android-arm64`)

STRATA includes an experimental **`android-arm64`** (`arm64-v8a` / `EM_AARCH64=183`) cross-compilation target producing **static, zero-libc, strictly W^X ELF64** binaries that run directly on Android 7.0–16+ kernels (Termux or `adb shell`).

## Quick Start

Cross-compile from Linux `x86_64` (or GitHub Actions CI):

```bash
make bootstrap
./build/strata build --target android-arm64 examples/hello.core -o build/hello-android.elf
# or directly via stratac:
./build/stratac --android examples/hello.core build/hello-android.elf
# or using the verifying wrapper (checks EM_AARCH64, W^X, 64 KB align, PT_GNU_STACK, PT_NOTE):
make android FILE=examples/hello.core OUT=build/hello-android.elf
```

Push and execute immediately on a connected device via `adb`:

```bash
./scripts/android_build.sh --push examples/hello.core build/hello-android.elf
```

## Running in Termux

Android mounts `/sdcard` / `~/storage/*` with **`noexec`**. Copy binaries into Termux's executable `$HOME` or `$PREFIX/bin`:

```bash
cp ~/storage/downloads/hello-android.elf ~/hello
chmod +x ~/hello
~/hello
```

## Android ELF64 Compliance

When `--target android-arm64` / `--android` is selected, `compiler/src/81_arm64_stmt.core` emits:

- **`EM_AARCH64` (183)**, little-endian, static zero-libc (no `PT_INTERP`, no `PT_DYNAMIC`).
- **Strict W^X segments**: separate `R-X` (`.text`), `R--` (`.rodata`), and `RW-` (`.rwdata` + `.bss`) `PT_LOAD` segments — zero `RWE`/`RWX`.
- **64 KB (`0x10000`) `PT_LOAD` alignment**: satisfies both legacy 4 KB devices and **Android 15/16+ mandatory 16 KB page-size alignment (`0x4000`)**.
- **`PT_GNU_STACK` (`PF_R | PF_W`)**: explicit non-executable stack.
- **`PT_NOTE` `.note.android.ident`**: `Android` ident note targeting **API 24** (Android 7.0+).
- **Android/Linux AArch64 syscalls**: `openat` (56), `unlinkat` (35), `mkdirat` (34), `renameat` (38), `faccessat` (48), `fchmodat` (53), `read` (63), `write` (64), `close` (57), `lseek` (62), `fstat` (80), `fsync` (82), `fdatasync` (83), `dup`/`dup3` (23/24), `pipe2` (59), `getcwd` (17), `chdir` (49), `ftruncate` (46), `brk` (214), `munmap` (215), `mmap` (222), `mprotect` (226), `clock_gettime` (113), `nanosleep` (101), `getpid`/`gettid`/`getuid`/`geteuid`/`getgid`/`getegid`, `kill` (129), `getrandom` (278), and BSD socket syscalls (`198..210`).

## Current Honest Status

- **Cross-compiling *for* Android (`x86_64 Linux` → `android-arm64`)**: works today for the ARM64 Core 0–4 backend subset (`i64`, `f64`, `[]u8`, `buf`, `table`, `struct`, `enum`, `match`, `defer`, atomics, `std.sys`, `std.math`, etc.). Compiler address relocations now emit **2-instruction PC-relative `ADRP + ADD` (`8 B`)** with zero absolute `0x400000` references in `.text`.
- **Android GUI (`NativeActivity`, zero Kotlin/Java/Gradle/NDK/C)**: see [ANDROID_VULKAN.md](ANDROID_VULKAN.md) for the pure-STRATA `libstrata_native.so` (CPU zero-copy `ANativeWindow`) and `libstrata_vulkan.so` (Vulkan 1.1 + SPIR-V 1.3 SDF + `AChoreographer` VSync) backends and `.github/workflows/android-vulkan.yml` CI.
- **Self-hosting *on* Android/Termux (`stratac` running natively on `arm64-v8a`)**: native self-hosting and a bit-identical compiler fixed point are recorded in [CHANGELOG.md](../CHANGELOG.md), verified on Android ARM64 hardware. The checked-in `bin/` seed remains `linux-x86_64`; the ARM64 compiler is cross-built from that seed.
- **Automated verification:** the x86-64 CI job checks ELF structure and selected instruction encodings. The `linux-arm64-native` CI job also runs the compiler on a native ARM64 runner and checks its fixed point plus a generated executable. See the verification levels in [COMPATIBILITY.md](COMPATIBILITY.md).
