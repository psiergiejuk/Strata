# STRATA ESP32 Examples (Option B: C99 / ESP-IDF / Arduino)

See [`docs/ESP32.md`](../../docs/ESP32.md) for full chip matrix, API reference, and troubleshooting/fixes.

## Quick Test on Desktop (No Hardware Required)

```sh
./scripts/esp32_build.sh host-test examples/esp32/blink_sensor/app.core esp32c3
```

## Build & Flash with ESP-IDF v5.x

```sh
./scripts/esp32_build.sh idf-build examples/esp32/blink_sensor esp32c3
./scripts/esp32_build.sh flash examples/esp32/blink_sensor /dev/ttyACM0
./scripts/esp32_build.sh monitor examples/esp32/blink_sensor /dev/ttyACM0
```

## Generate Arduino-ESP32 Sketch (`.ino`)

```sh
./build/strata-esp32 --chip esp32s3 --arduino examples/esp32/blink_sensor/app.core /tmp/blink_sensor.ino
```
Copy `examples/esp32/common/strata_esp32.h` and `strata_esp32_idf.c` (renamed `.cpp`/`.c`) next to the sketch, or use `./scripts/esp32_build.sh init`.
