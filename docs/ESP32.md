# ESP32 Support (Option B: C99 / ESP-IDF v5.x / Arduino-ESP32)

STRATA supports all **ESP32 microcontroller families** via **Option B**: the native, zero-Python, zero-libc, static W^X transpiler **`strata-esp32`** (`tools/strata_esp32.core` -> `build/strata-esp32`).

Rather than duplicating Xtensa LX6/LX7 and RV32 codegen inside `build/stratac` (keeping `stratac` small and strictly zero-libc), `strata-esp32` transpiles STRATA `.core` firmware (plus local relative imports and `import std.esp32`) into strict, zero-heap **ISO C99** (`-std=c99 -Wall -Wextra -Werror -pedantic`), which compiles seamlessly with:

- **ESP-IDF v5.x** (and v4.4+ compatibility guards) via `examples/esp32/common/strata_esp32_idf.c`
- **Arduino-ESP32** (`.ino` sketches via `--arduino` / `--target esp32-arduino`)
- **Desktop Host Simulation** (`gcc -DSTRATA_ESP32_HOST`) via `examples/esp32/common/strata_esp32_host.c` — zero hardware required for CI and unit tests.

> **Verification honesty:** Transpilation, strict ISO C99 compilation (`gcc -std=c99 -Wall -Wextra -Werror -pedantic`), and host-mock execution are verified natively on Linux. Real firmware flashing/execution requires the user's ESP-IDF (`idf.py`) or Arduino-ESP32 toolchain and target board.

---

## 1. Supported ESP32 Chip Matrix

| Target flag (`--target` / `--chip`) | ISA | Wi-Fi / BLE | Default LED | Default I2C SDA / SCL | Macro defined |
|---|---|---|---|---|---|
| `esp32` | Xtensa LX6 (dual-core) | Wi-Fi + BT/BLE | GPIO 2 | 21 / 22 | `STRATA_ESP32_CHIP_ESP32` |
| `esp32-s2` / `esp32s2` | Xtensa LX7 (single-core) | Wi-Fi only | GPIO 15 | 33 / 34 | `STRATA_ESP32_CHIP_ESP32S2` |
| `esp32-s3` / `esp32s3` | Xtensa LX7 (dual-core) | Wi-Fi + BLE 5 | GPIO 48 | 8 / 9 | `STRATA_ESP32_CHIP_ESP32S3` |
| `esp32-c3` / `esp32c3` | RISC-V RV32IMC | Wi-Fi + BLE 5 | GPIO 8 | 8 / 9 | `STRATA_ESP32_CHIP_ESP32C3` |
| `esp32-c6` / `esp32c6` | RISC-V RV32IMAC | Wi-Fi 6 + BLE 5 + 802.15.4 | GPIO 8 | 6 / 7 | `STRATA_ESP32_CHIP_ESP32C6` |
| `esp32-h2` / `esp32h2` | RISC-V RV32IMAC | BLE 5 + 802.15.4 (**no Wi-Fi**) | GPIO 8 | 1 / 2 | `STRATA_ESP32_CHIP_ESP32H2` |
| `esp32-p4` / `esp32p4` | RISC-V RV32IMAFC | External radio (**no built-in Wi-Fi**) | GPIO 2 | 7 / 8 | `STRATA_ESP32_CHIP_ESP32P4` |
| `esp32-arduino` | Any ESP32 board in Arduino IDE | Via Arduino-ESP32 | Board default | Board default | `STRATA_ESP32_CHIP_ESP32` |

---

## 2. Quickstart

### A. Build the STRATA toolchain (includes `build/strata-esp32`)

```sh
make bootstrap
./scripts/esp32_build.sh doctor
```

### B. Desktop host simulation (zero hardware required)

```sh
./scripts/esp32_build.sh host-test examples/esp32/blink_sensor/app.core esp32c3
# or via Makefile:
make esp32-smoke
```

### C. Transpile directly via `strata build` or `strata-esp32`

```sh
./build/strata build --target esp32-c3 examples/esp32/blink_sensor/app.core -o /tmp/app_gen.c
./build/strata build --target esp32-arduino examples/esp32/blink_sensor/app.core -o /tmp/app.ino
./build/strata-esp32 --chip esp32s3 --json examples/esp32/blink_sensor/app.core /tmp/app_gen.c
```

### D. Scaffold, build, flash & monitor with ESP-IDF v5.x

```sh
. "$IDF_PATH/export.sh"
./scripts/esp32_build.sh init ./my_esp32_fw examples/esp32/blink_sensor/app.core esp32c3
./scripts/esp32_build.sh idf-build ./my_esp32_fw esp32c3
./scripts/esp32_build.sh flash ./my_esp32_fw /dev/ttyACM0
./scripts/esp32_build.sh monitor ./my_esp32_fw /dev/ttyACM0
```

### E. Arduino-ESP32 workflow

1. Generate the sketch:
   ```sh
   ./scripts/esp32_build.sh arduino examples/esp32/blink_sensor/app.core my_sketch/my_sketch.ino esp32s3
   ```
2. Copy `examples/esp32/common/strata_esp32.h` and `examples/esp32/common/strata_esp32_idf.c` into `my_sketch/`.
   *(ESP32 Arduino Core 3.x wraps ESP-IDF 5.x, so `strata_esp32_idf.c` compiles inside Arduino sketches; see Troubleshooting §5.11 if using Arduino Core 2.x.)*

---

## 3. Language Support Matrix (`strata-esp32`)

| Construct | Lowered C99 | Status / Notes |
|---|---|---|
| `i64`, `u64`, `i32`, `u32`, `i16`, `u16`, `i8`, `u8`, `bool` | `int64_t` / `int32_t` (integers), `1`/`0` | Full; integer literals `>= 10` chars get `LL` suffix for 32-bit safety |
| `f64`, `f32`, `[]u8` | `double`, `float`, `strata_slice_u8` | Full |
| `const`, `var`, `buf name[N]` | `static const`, `static`, `static uint8_t name[N]` | Full, zero heap |
| `struct` (single/multi-line) + `Name(a, b)` / `Name { f: v }` | `typedef struct`, C99 compound literal `(Name){ a, b }` | Full ISO C99 (no `__typeof__`). Note: host `strata check` passes struct fields or `fn Name.m(self: Name)` UFCS rather than struct-by-value args |
| `enum` + `Enum.Variant` | `typedef enum { Enum_Variant }` | Full |
| `fn`, `pub fn`, expression-body `=`, `@iram` | Prototypes + definitions (`STRATA_IRAM` = `IRAM_ATTR`) | Full; forward declarations auto-generated |
| `if`/`else if`/`else`, `while`, `loop`, `for i in a..b` / `..=` | Native C99 control flow | Full |
| `match expr { A \| B => ..., _ => ... }` | `if` / `else if` / `else` chain | Full |
| `defer expr` | LIFO cleanup emitted before `return` / function exit | Up to 8 defers per function |
| `print("lit")`, `print("k={v}")`, `print(expr)` | `printf` with `PRId64`, `%.6f`, `%s` | Full; simple ident interpolation inside `{}` |
| `abs`, `min`, `max`, `clamp`, `f64_to_bits`, `f64_from_bits` | `strata_*` inline helpers | Full |
| `__mem_ld8/st8/ld32/st32/ld64/st64` | `volatile` MMIO dereference (`uintptr_t`) | Full — direct ESP32 register access supported |
| `assert(cond)`, `exit(code)` | `strata_esp32_assert` / `strata_esp32_exit` | Logs line & aborts (IDF) or exits (host) |
| `import std.esp32` | `#include "strata_esp32.h"` + `esp32.*` -> `strata_esp32_*` | Full |
| Local `import foo` | Splices `<dir>/foo.core` (or `-I <dir>/foo.core`) | Supported; call imported functions directly by name |
| `test "..." { ... }` blocks | Skipped in firmware C output (run on host via `strata test`) | Full |
| OS-only `std.*` (`wayland`, `ui`, `net`, `http`, `vulkan`, `fs`, `os`, `process`, `ipc`, `tensor`, `sync`, `channel`, ...) | **Hard compile error** pointing here | Intentionally rejected (no silent stubs) |

**Static transpiler limits:** source <= 256 KB (after local imports), output <= 256 KB, tokens <= 32,760, structs <= 64, enums <= 32, globals <= 256, functions <= 128, locals/fn <= 128, defers/fn <= 8.

---

## 4. `std.esp32` HAL API Reference

All functions are declared in `std/esp32.core` (host-safe `@no_alloc` stubs) and implemented in `examples/esp32/common/strata_esp32_idf.c` (ESP-IDF) and `strata_esp32_host.c` (desktop mock).

- **Constants:** `LOW()`, `HIGH()`, `INPUT()`, `OUTPUT()`, `INPUT_PULLUP()`, `INPUT_PULLDOWN()`, `LED_BUILTIN()`
- **GPIO:** `gpio_mode(pin, mode)`, `gpio_write(pin, val)`, `gpio_read(pin)`
- **Timing / Power / WDT:** `delay_ms(ms)`, `delay_us(us)`, `millis()`, `micros()`, `yield()`, `wdt_reset()`, `deep_sleep_ms(ms)`, `restart()`
- **Logging / UART:** `log_info(msg)`, `log_warn(msg)`, `log_err(msg)`, `uart_init(port, baud, tx, rx)`, `uart_write(port, data)`, `uart_read_byte(port)`
- **PWM (LEDC):** `pwm_init(channel, pin, freq_hz, res_bits)`, `pwm_write(channel, duty)`
- **ADC:** `adc_init(pin)`, `adc_read_mv(pin)`
- **I2C:** `i2c_init(port, sda, scl, freq_hz)`, `i2c_write_reg(port, addr, reg, val)`, `i2c_read_reg(port, addr, reg)`
- **NVS (flash KV):** `nvs_init()`, `nvs_set_i64(key, val)`, `nvs_get_i64(key, def_val)`
- **Wi-Fi STA:** `wifi_connect(ssid, pass, timeout_ms)`, `wifi_status()`, `wifi_disconnect()`, `wifi_rssi()`
- **System:** `chip_id()`, `free_heap()`

---

## 5. Troubleshooting & Fixes Guide

### 5.1 ESP-IDF v4.x -> v5.x Breaking API Changes
- **Symptom:** `fatal error: driver/adc.h: No such file or directory` or `i2c_master.h` missing, or `uart_config_t has no member named source_clk`.
- **Fix (already applied in `strata_esp32_idf.c`):**
  - ADC uses `#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)` -> `esp_adc/adc_oneshot.h` (with `ADC_ATTEN_DB_12` — note `ADC_ATTEN_DB_11` was deprecated in IDF 5.2+).
  - I2C uses `#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 3, 0)` -> `driver/i2c_master.h` (falls back to legacy `driver/i2c.h` on IDF 4.4–5.2).
  - `uart_config_t.source_clk = UART_SCLK_DEFAULT` is guarded for IDF >= 5.0.
  - Ensure `main/CMakeLists.txt` lists `REQUIRES driver esp_adc esp_timer esp_wifi esp_event esp_netif nvs_flash log esp_system`.
  - On **IDF v4.x**, remove `esp_adc` from `REQUIRES` (ADC lives inside `driver`).

### 5.2 Stack Overflow / `Guru Meditation Error: Core 0 panic'ed`
- **Symptom:** Crash inside `app_main` / `setup` / deep function calls, or `Stack canary watchpoint triggered (main)`.
- **Cause:** Default ESP-IDF `main` task stack is 3584 bytes; STRATA uses 64-bit `i64` (`int64_t`) locals by default.
- **Fix:**
  1. Set `CONFIG_ESP_MAIN_TASK_STACK_SIZE=8192` in `sdkconfig.defaults` (already included in `examples/esp32/blink_sensor/sdkconfig.defaults`).
  2. Move large arrays out of functions into module-level `buf g_buf[N]` (placed in `.bss`, zero stack usage).
  3. Prefer `i32` / `f32` for tight sensor buffers and avoid unbounded recursion.

### 5.3 Task Watchdog Trigger (`task_wdt: Task watchdog got triggered`)
- **Symptom:** Periodic resets or watchdog warnings in tight `loop` / `for` code.
- **Fix:**
  - Always call `esp32.delay_ms(1)` or `esp32.yield()` inside long-running loops.
  - `strata_esp32_delay_ms()` forces `ticks = 1` when `pdMS_TO_TICKS(ms) == 0` so `delay_ms(1)` never busy-spins with `CONFIG_FREERTOS_HZ=100`.
  - Keep `CONFIG_FREERTOS_HZ=1000` and `CONFIG_ESP_TASK_WDT_TIMEOUT_S=10` (set in `sdkconfig.defaults`).
  - Use `defer esp32.wdt_reset()` inside long sensor sampling functions.

### 5.4 `Cache disabled but cached memory region accessed` (IRAM Placement)
- **Symptom:** Crash when calling a STRATA helper from a hardware timer/GPIO ISR or during flash writes (`nvs_set_i64`).
- **Fix:** Annotate ISR-called functions with `@iram` directly above `fn`:
  ```core
  @iram
  fn on_pulse() { ... }
  ```
  `strata-esp32` emits `STRATA_IRAM` (`IRAM_ATTR` on ESP-IDF, empty on host). Keep `@iram` functions small and avoid `print()`/`printf()` inside ISRs.

### 5.5 No Serial Output on ESP32-C3 / C6 / S3 (USB Serial/JTAG vs UART0)
- **Symptom:** Board flashes successfully, `idf.py monitor` shows blank screen.
- **Cause:** Dev boards wired directly to native USB use USB Serial/JTAG instead of UART0.
- **Fix:** Uncomment `CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y` in `sdkconfig.defaults`, run `idf.py fullclean && idf.py build flash monitor`.

### 5.6 Serial Port Permission Denied (`/dev/ttyUSB0` or `/dev/ttyACM0`)
- **Symptom:** `could not open port '/dev/ttyACM0': Permission denied`.
- **Fix:**
  ```sh
  sudo usermod -aG dialout "$USER"   # Debian/Ubuntu (use 'uucp' on Arch/Fedora)
  # Log out and back in, then verify:
  ./scripts/esp32_build.sh doctor
  ```

### 5.7 Strapping Pins & Boot Failures (Hardware Gotchas)
Avoid attaching pull-downs/LEDs/sensors that override boot mode on these pins:
- **ESP32 (classic):** GPIO 0 (boot mode), GPIO 2 (must float/low on flash), GPIO 12 (flash voltage — **pulling high causes 1.8 V boot crash!**), GPIO 15 (boot log).
- **ESP32-C3:** GPIO 2, GPIO 8 (often onboard inverted RGB/LED), GPIO 9 (BOOT button).
- **ESP32-S3:** GPIO 0, GPIO 3, GPIO 45, GPIO 46.
- **ESP32-C6 / H2:** GPIO 8, GPIO 9.

### 5.8 C Reserved Identifier Shadowing (`free`, `malloc`, `main`, `printf`, `errno`)
- **Symptom:** Conflicting type / macro error in ESP-IDF/Arduino builds when compiling `app_gen.c` (host build may still succeed if `<stdlib.h>` isn't included directly).
- **Fix:** Never name a STRATA variable or function `free`, `malloc`, `calloc`, `realloc`, `printf`, `main`, `exit`, `abort`, `errno`, or `NULL`. Use `heap_free` instead of `free`.

### 5.9 `print("x={expr}")` & Newlib-Nano `int64_t` Format Specifiers
- **Symptom:** Garbage digits or literal `lld` printed for `i64` values on older toolchains.
- **Fix:** `strata-esp32` always emits `PRIu64`/`PRId64` from `<inttypes.h>` (`printf("val=%" PRId64 "\n", (int64_t)(val))`). Complex expressions inside `{...}` (e.g., `print("x={a+b}")`) are not parsed — bind to a local first: `s = a + b; print("x={s}")`.

### 5.10 `<stdlib-fixes>`: Replacing Rejected OS-Only `std.*` Imports
| Rejected import | Replacement on ESP32 |
|---|---|
| `std.net`, `std.http` | `esp32.wifi_connect(...)` + ESP-IDF `esp_http_client` C shim |
| `std.fs`, `std.file`, `std.os` | `esp32.nvs_set_i64` / `esp32.nvs_get_i64` (or SPIFFS/LittleFS C shim) |
| `std.time`, `std.datetime` | `esp32.millis()`, `esp32.micros()`, `esp32.delay_ms()` |
| `std.log` | `esp32.log_info()`, `esp32.log_warn()`, `esp32.log_err()`, `print()` |
| `std.ui`, `std.wayland`, `std.gfx` | SPI/I2C display driver (e.g. LVGL / SSD1306 over `esp32.i2c_write_reg`) |
| `std.process`, `std.ipc`, `std.channel` | FreeRTOS tasks/queues in a thin C shim |

### 5.11 Arduino-ESP32 Core 2.x vs 3.x & Prototype Ordering
- **Arduino Core 3.x** (ESP-IDF 5.1+) compiles `strata_esp32_idf.c` directly.
- **Arduino Core 2.x** (ESP-IDF 4.4) hits the legacy `adc`/`i2c` branches automatically via `#if ESP_IDF_VERSION` guards.
- Note: Arduino's `.ino` preprocessor auto-generates function prototypes at the top of the file; `strata-esp32 --arduino` already emits complete C99 forward declarations after `typedef struct`/`typedef enum` so custom struct types resolve cleanly.

### 5.12 `Brownout detector was triggered` / Wi-Fi Current Spikes
- **Symptom:** Board resets immediately when `esp32.wifi_connect(...)` runs.
- **Fix:** Use a shorter/thicker USB data cable and a stable 5 V >= 500 mA (1 A recommended) supply; add a 100–470 µF electrolytic capacitor across 3.3 V / GND near the module.

### 5.13 Wi-Fi on ESP32-H2 / ESP32-P4
- Neither `ESP32-H2` nor `ESP32-P4` has built-in Wi-Fi (`CONFIG_SOC_WIFI_SUPPORTED == 0`). `strata_esp32_wifi_connect()` safely logs a warning and returns `-1` instead of failing to compile.

### 5.14 Performance & Flash Size on 32-bit Xtensa / RV32
- Always compile with `-Os` (enabled by `CONFIG_COMPILER_OPTIMIZATION_SIZE=y` and component `CMakeLists.txt`).
- Avoid `f64` inside hot loops on chips without an FPU (`ESP32-C3`, `C6`, `H2`); prefer integer fixed-point math (`mv * 255 / 3300`) or `f32` on `ESP32`/`S3`/`P4`.

### 5.15 Rebuilding After Editing `tools/strata_esp32.core`
```sh
make bootstrap
./scripts/esp32_build.sh host-test examples/esp32/blink_sensor/app.core esp32c3
./scripts/check_golden.sh
```
Remember G5 limits: `tools/strata_esp32.core <= 1500` lines, every function `<= 320` lines.

---

## 6. Future Option A (Native `rv32imc` Bare-Metal) Note
Option B covers **all** ESP32 chips including Xtensa (`ESP32`, `S2`, `S3`) and Wi-Fi/BLE via ESP-IDF. A future native pure-STRATA bare-metal backend (`rv32imc` for `ESP32-C3`/`C6`/`H2` only) can reuse `std/esp32.core`'s exact HAL signatures and `examples/esp32/blink_sensor/app.core` without changing user firmware code.
