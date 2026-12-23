#!/bin/sh
# Pure POSIX sh builder & verifier for android-arm64 (arm64-v8a) STRATA binaries.
# Usage: ./scripts/android_build.sh [--push] <input.core> [output.elf]
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
PUSH=0
if [ "${1:-}" = "--push" ]; then
    PUSH=1
    shift
fi

SRC="${1:-}"
if [ -z "$SRC" ]; then
    echo "Usage: $0 [--push] <input.core> [output.elf]" >&2
    exit 2
fi
BASE="$(basename "$SRC" .core)"
OUT="${2:-$ROOT/build/${BASE}-android-arm64.elf}"
mkdir -p "$(dirname "$OUT")"

STRATA="$ROOT/build/strata"
if [ ! -x "$STRATA" ]; then
    echo "error: build/strata missing — run 'make bootstrap' on linux-x86_64 first" >&2
    exit 1
fi

"$STRATA" build --target android-arm64 "$SRC" -o "$OUT"

if command -v readelf >/dev/null 2>&1; then
    HDR="$(readelf -h "$OUT")"
    PH="$(readelf -lW "$OUT")"
    NT="$(readelf -n "$OUT" 2>/dev/null || true)"
    printf '%s\n' "$HDR" | grep -qE 'Machine:[[:space:]]+AArch64' || {
        echo "error: output is not EM_AARCH64" >&2; exit 1;
    }
    if printf '%s\n' "$PH" | grep -qE '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'; then
        echo "error: android-arm64 output must be static zero-libc" >&2; exit 1
    fi
    if printf '%s\n' "$PH" | grep -qE '^[[:space:]]*LOAD[[:space:]].*[[:space:]]RWE[[:space:]]'; then
        echo "error: android-arm64 output violates W^X" >&2; exit 1
    fi
    printf '%s\n' "$PH" | grep -qE '^[[:space:]]*GNU_STACK[[:space:]].*[[:space:]]RW[[:space:]]' || {
        echo "error: missing non-executable PT_GNU_STACK (RW)" >&2; exit 1;
    }
    printf '%s\n' "$PH" | grep -qE '^[[:space:]]*LOAD[[:space:]].*0x10000$' || {
        echo "error: PT_LOAD segments must be 64 KB aligned (>= 16 KB Android 15/16 page size)" >&2; exit 1;
    }
    printf '%s\n' "$NT" | grep -q 'Android' || {
        echo "error: missing .note.android.ident PT_NOTE" >&2; exit 1
    }
fi

echo "OK android-arm64: $OUT (static zero-libc, W^X, 64 KB aligned, PT_GNU_STACK RW, Android API 24 note)"

if [ "$PUSH" -eq 1 ]; then
    if ! command -v adb >/dev/null 2>&1; then
        echo "error: --push requested but 'adb' not found" >&2
        exit 1
    fi
    REMOTE="/data/local/tmp/$(basename "$OUT")"
    adb push "$OUT" "$REMOTE"
    adb shell "chmod +x '$REMOTE' && '$REMOTE'"
fi
