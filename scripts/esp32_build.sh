#!/bin/sh
# STRATA ESP32 Build Helper (Option B: C99 / ESP-IDF v5.x / Arduino-ESP32)
# Zero-Python pure POSIX shell wrapper around build/strata-esp32 + host gcc / idf.py.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
TRANSPILER="$ROOT/build/strata-esp32"
COMMON_DIR="$ROOT/examples/esp32/common"

usage() {
    cat <<'EOF'
Usage: scripts/esp32_build.sh <command> [args...]

Commands:
  transpile <app.core> <out.c> [chip]      Transpile STRATA source to strict C99
  arduino   <app.core> <out.ino> [chip]    Transpile to Arduino-ESP32 sketch (.ino)
  host-test <app.core> [chip]              Transpile + compile with host gcc (-std=c99 -Werror -pedantic) + run
  init      <dir> <app.core> [chip]        Scaffold a complete ESP-IDF v5.x project in <dir>
  idf-build <project_dir> [chip]           Run transpile + idf.py set-target/build
  flash     <project_dir> <serial_port>    Flash firmware via idf.py
  monitor   <project_dir> <serial_port>    Open serial monitor via idf.py
  doctor                                   Check host/ESP-IDF toolchains & serial permissions

Chips: esp32 | esp32s2 | esp32s3 | esp32c3 | esp32c6 | esp32h2 | esp32p4
EOF
}

need_transpiler() {
    if [ ! -x "$TRANSPILER" ]; then
        echo "error: $TRANSPILER missing — run 'make bootstrap' first" >&2
        exit 1
    fi
}

CMD="${1:-}"
[ -n "$CMD" ] || { usage; exit 2; }
shift

case "$CMD" in
    transpile)
        APP="${1:-}"; OUT="${2:-}"; CHIP="${3:-esp32}"
        [ -n "$APP" ] && [ -n "$OUT" ] || { usage; exit 2; }
        need_transpiler
        "$TRANSPILER" --chip "$CHIP" "$APP" "$OUT"
        echo "OK: transpiled $APP -> $OUT (chip=$CHIP)"
        ;;
    arduino)
        APP="${1:-}"; OUT="${2:-}"; CHIP="${3:-esp32}"
        [ -n "$APP" ] && [ -n "$OUT" ] || { usage; exit 2; }
        need_transpiler
        "$TRANSPILER" --chip "$CHIP" --arduino "$APP" "$OUT"
        echo "OK: generated Arduino sketch $APP -> $OUT (chip=$CHIP)"
        ;;
    host-test)
        APP="${1:-}"; CHIP="${2:-esp32c3}"
        [ -n "$APP" ] || { usage; exit 2; }
        need_transpiler
        command -v gcc >/dev/null 2>&1 || { echo "error: gcc not found for host-test" >&2; exit 1; }
        TMPD="$(mktemp -d)"
        trap 'rm -rf "$TMPD"' EXIT
        "$TRANSPILER" --chip "$CHIP" "$APP" "$TMPD/app_gen.c"
        gcc -std=c99 -Wall -Wextra -Werror -pedantic -DSTRATA_ESP32_HOST \
            -I"$COMMON_DIR" "$TMPD/app_gen.c" "$COMMON_DIR/strata_esp32_host.c" \
            -lm -o "$TMPD/app_sim"
        "$TMPD/app_sim"
        echo "OK: host-test passed ($APP, chip=$CHIP)"
        ;;
    init)
        DIR="${1:-}"; APP="${2:-}"; CHIP="${3:-esp32c3}"
        [ -n "$DIR" ] && [ -n "$APP" ] || { usage; exit 2; }
        need_transpiler
        mkdir -p "$DIR/main" "$DIR/common"
        cp "$APP" "$DIR/app.core"
        cp "$COMMON_DIR/strata_esp32.h" "$COMMON_DIR/strata_esp32_idf.c" "$COMMON_DIR/strata_esp32_host.c" "$DIR/common/"
        "$TRANSPILER" --chip "$CHIP" "$DIR/app.core" "$DIR/main/app_gen.c"
        PROJ="$(basename "$DIR")"
        cat > "$DIR/CMakeLists.txt" <<EOF
cmake_minimum_required(VERSION 3.16)
include(\$ENV{IDF_PATH}/tools/cmake/project.cmake)
project($PROJ)
EOF
        cat > "$DIR/main/CMakeLists.txt" <<'EOF'
idf_component_register(
    SRCS "app_gen.c" "../common/strata_esp32_idf.c"
    INCLUDE_DIRS "." "../common"
    REQUIRES driver esp_adc esp_timer esp_wifi esp_event esp_netif nvs_flash log esp_system
)
target_compile_options(${COMPONENT_LIB} PRIVATE -std=c99 -Wall -Wextra -Os)
EOF
        cp "$ROOT/examples/esp32/blink_sensor/sdkconfig.defaults" "$DIR/sdkconfig.defaults"
        echo "OK: initialized ESP-IDF project in $DIR (chip=$CHIP)"
        ;;
    idf-build)
        DIR="${1:-}"; CHIP="${2:-esp32c3}"
        [ -n "$DIR" ] || { usage; exit 2; }
        need_transpiler
        command -v idf.py >/dev/null 2>&1 || { echo "error: idf.py not found (source \$IDF_PATH/export.sh; see docs/ESP32.md)" >&2; exit 1; }
        if [ -f "$DIR/app.core" ]; then
            "$TRANSPILER" --chip "$CHIP" "$DIR/app.core" "$DIR/main/app_gen.c"
        fi
        IDF_CHIP="$(printf '%s' "$CHIP" | tr -d '-')"
        (cd "$DIR" && idf.py set-target "$IDF_CHIP" && idf.py build)
        ;;
    flash)
        DIR="${1:-}"; PORT="${2:-}"
        [ -n "$DIR" ] && [ -n "$PORT" ] || { usage; exit 2; }
        command -v idf.py >/dev/null 2>&1 || { echo "error: idf.py not found" >&2; exit 1; }
        (cd "$DIR" && idf.py -p "$PORT" flash)
        ;;
    monitor)
        DIR="${1:-}"; PORT="${2:-}"
        [ -n "$DIR" ] && [ -n "$PORT" ] || { usage; exit 2; }
        command -v idf.py >/dev/null 2>&1 || { echo "error: idf.py not found" >&2; exit 1; }
        (cd "$DIR" && idf.py -p "$PORT" monitor)
        ;;
    doctor)
        echo "=== STRATA ESP32 Doctor ==="
        [ -x "$TRANSPILER" ] && echo "[OK] strata-esp32: $TRANSPILER" || echo "[MISSING] build/strata-esp32 (run 'make bootstrap')"
        for t in gcc idf.py xtensa-esp32-elf-gcc xtensa-esp32s3-elf-gcc riscv32-esp-elf-gcc esptool.py; do
            if command -v "$t" >/dev/null 2>&1; then
                echo "[OK] $t: $(command -v "$t")"
            else
                echo "[MISSING] $t"
            fi
        done
        if [ -n "${IDF_PATH:-}" ]; then echo "[OK] IDF_PATH=$IDF_PATH"; else echo "[MISSING] IDF_PATH (source export.sh)"; fi
        if id -nG 2>/dev/null | grep -qE '\b(dialout|uucp)\b'; then
            echo "[OK] serial group (dialout/uucp)"
        else
            echo "[WARN] user not in dialout/uucp group (fix: sudo usermod -aG dialout \$USER)"
        fi
        ;;
    *)
        usage; exit 2
        ;;
esac
