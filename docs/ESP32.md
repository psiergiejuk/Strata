# ESP32-C3 Bare-Metal Target (`esp32-c3`, RV32IM)

Zero-C, zero-`gcc`, zero-CMake, zero-ESP-IDF native RISC-V backend built directly into `stratac` (`compiler/src/77_rv32.core`, ~387 lines).
Emits standard 32-bit **RV32IM** instructions (executed natively by ESP32-C3's RV32IMC core) packed directly into an Espressif `0xE9` firmware image (`chip_id = 0x0005`, IRAM load/entry `0x40380000`, DIO `0x02`, 4 MB / 40 MHz `0x20`, `hash_appended = 0`, 16-byte padding, `0xEF` XOR checksum).

## Build & Flash

```sh
./build/strata build --target esp32-c3 examples/esp32_c3/blink.core -o build/esp32c3_blink.bin
# or directly:
./build/stratac --rv32 examples/esp32_c3/blink.core build/esp32c3_blink.bin

# Flash directly to offset 0x0 (no 2nd-stage bootloader required; ROM loads IRAM segment and jumps to 0x40380000):
esptool --chip esp32c3 write_flash 0x0 build/esp32c3_blink.bin
```

## Startup Prologue & Built-ins

On entry at `0x40380000`, `stratac --rv32` emits:
1. `sp = 0x3FCDE000` (top of ESP32-C3 DRAM stack area).
2. Watchdog disable sequence matching `openocd-esp32/tcl/target/esp32c3.cfg`:
   - `TIMG0` WDT (`0x6001F064 = 0x50D83AA1`, `0x6001F048 = 0`, clr `0x6001F07C = 2`)
   - `TIMG1` WDT (`0x60020064 = 0x50D83AA1`, `0x60020048 = 0`, clr `0x6002007C = 2`)
   - `RTC WDT` (`0x600080A8 = 0x50D83AA1`, `0x60008090 = 0`)
   - `Super WDT` (`0x600080B0 = 0x8F1D312A`, `0x600080AC = 0x84B00000`)
3. Shared `uart_putc` helper polling `UART0_STATUS_REG (0x6000001C)` TX FIFO count `[23:16] < 120`, writing bytes to `UART0_FIFO_REG (0x60000000)` (ROM initializes UART0 at 115200 8N1 before handoff).

Hardware intrinsics & supported bare-metal subset:
- `gpio_out(pin)` — configures `GPIO_FUNCn_OUT_SEL_CFG_REG (0x60004554 + pin*4) = 0x280` (`SIG_GPIO_OUT_IDX | OEN_SEL`) and enables output via `GPIO_ENABLE_W1TS_REG (0x60004024)`.
- `gpio_set(pin)` / `gpio_clr(pin)` — `GPIO_OUT_W1TS_REG (0x60004008)` / `GPIO_OUT_W1TC_REG (0x6000400C)`.
- `gpio_get(pin)` — reads bit `pin` from `GPIO_IN_REG (0x6000403C)`.
- `delay_cycles(n)` — busy-wait decrement loop.
- `__mem_ld32(addr)` / `__mem_st32(addr, val)` / `__mem_ld8(addr)` / `__mem_st8(addr, val)` — raw MMIO.
- `print("literal")` — writes literal + `\r\n` over UART0 FIFO.
- `const`, `fn` (up to 4 args, up to 64 locals per frame, full recursion), `return`, `exit`, `if`/`else`, `loop`/`while`, RV32IM integer/bitwise/comparison/logical ops (`+ - * / % & | ^ << >> == != < <= > >= and or not`).

## Honest Scope & Boundaries

- **ESP32-C3 only** (classic ESP32 / S2 / S3 are Xtensa; C6/H2 have shifted peripheral register maps).
- **No Wi-Fi / BLE / TLS / USB-Serial-JTAG** in pure zero-C bare-metal (Espressif's radio MAC/PHY stack is closed-source binary blobs requiring FreeRTOS/newlib).
- **No `import std.*`, no `f64`/float** (rejected loudly at compile time).
- **No RVC (16-bit compressed) encoding** yet — emits clean 32-bit RV32IM.
- **No global `var` / heap / structs** in this minimal v1 bare-metal subset (`const` + stack locals + direct MMIO).
- **Physical board verification** (`esptool write_flash 0x0`) has not yet been run on real silicon in CI; image headers, checksum, WDT writes, UART0, GPIO, and RV32IM execution are verified via emulation.
- The earlier Option B C99/ESP-IDF/Arduino transpiler (`tools/strata_esp32.core`) was intentionally removed from the repo so `stratac` remains the single compiler with zero foreign toolchain dependencies.

## Comparison with Android (`android-arm64`)

Audit result for Android in this repo:
- `compiler/src/78_arm64_enc.core`–`81_arm64_stmt.core`, `scripts/android_build.sh`, and `docs/ANDROID.md` are **already pure zero-C / zero-NDK / zero-Gradle native STRATA** (static AArch64 ELF64 binary for Termux/headless). No rewrite needed.
- `examples/android_ui/` now contains **zero Kotlin, zero Java, and zero Gradle** — it connects directly to `android.app.NativeActivity` (`android:hasCode="false"`) via a pure-STRATA-emitted `ET_DYN` shared library (`native_bridge.core` → `libstrata_native.so`, `DT_NEEDED: libandroid.so` only, zero `libc.so`, zero `DT_TEXTREL`).
