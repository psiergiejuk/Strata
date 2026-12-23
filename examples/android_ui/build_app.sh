#!/bin/sh
# Zero-Kotlin, zero-Java, zero-Gradle, zero-NDK, zero-GLSL Android NativeActivity builder.
# Default: builds libstrata_native.so (CPU zero-copy ANativeWindow).
# --vulkan: builds libstrata_vulkan.so (GPU Vulkan + SPIR-V 1.3 SDF + AChoreographer VSync).
set -eu

DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT="$(CDPATH= cd -- "$DIR/../.." && pwd)"
MODE="native"
if [ "${1:-}" = "--vulkan" ]; then
    MODE="vulkan"
    shift
fi
if [ "$MODE" = "vulkan" ]; then
    GEN_SRC="$DIR/native_vulkan.core"
    LIB_NAME="strata_vulkan"
    OUT_SO="${1:-$ROOT/build/libstrata_vulkan.so}"
    GOT_HEX="0000000200d0"
else
    GEN_SRC="$DIR/native_bridge.core"
    LIB_NAME="strata_native"
    OUT_SO="${1:-$ROOT/build/libstrata_native.so}"
    GOT_HEX="0000000200c0"
fi
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

"$ROOT/build/strata" build "$GEN_SRC" -o "$TMP/gen_so"
mkdir -p "$(dirname -- "$OUT_SO")"
"$TMP/gen_so" "$OUT_SO"

# Structural & Bionic linker verification (readelf)
EH="$(readelf -h "$OUT_SO")"
PH="$(readelf -lW "$OUT_SO")"
DY="$(readelf -d "$OUT_SO")"
DR="$(readelf -r --use-dynamic "$OUT_SO" 2>/dev/null || true)"

printf '%s\n' "$EH" | grep -q 'DYN (Shared object file)'
printf '%s\n' "$EH" | grep -q 'AArch64'
printf '%s\n' "$PH" | grep -qE 'LOAD.*R E 0x10000'
printf '%s\n' "$PH" | grep -qE 'LOAD.*R   0x10000'
printf '%s\n' "$PH" | grep -qE 'LOAD.*RW  0x10000'
printf '%s\n' "$PH" | grep -q 'GNU_STACK'
printf '%s\n' "$PH" | grep -q 'NOTE'
! printf '%s\n' "$PH" | grep -qE 'INTERP|RWE'
printf '%s\n' "$DY" | grep -q '\[libandroid.so\]'
if [ "$MODE" = "vulkan" ]; then
    printf '%s\n' "$DY" | grep -q '\[libvulkan.so\]'
fi
printf '%s\n' "$DY" | grep -q "\[lib${LIB_NAME}.so\]"
printf '%s\n' "$DY" | grep -q 'BIND_NOW'
! printf '%s\n' "$DY" | grep -qE 'TEXTREL|libc\.so'
printf '%s\n' "$DR" | grep -q "$GOT_HEX"
printf '%s\n' "$DR" | grep -q 'R_AARCH64_GLOB_DA'
grep -aq 'ANativeActivity_onCreate' "$OUT_SO"
echo "Verified Android ET_DYN shared library: $OUT_SO"

# Optional zero-Gradle APK packaging (requires Android SDK build-tools in PATH)
if command -v aapt2 >/dev/null 2>&1 && command -v zipalign >/dev/null 2>&1 && command -v apksigner >/dev/null 2>&1 && [ -n "${ANDROID_JAR:-}" ]; then
    APK_DIR="$ROOT/build/android_${LIB_NAME}_apk"
    rm -rf "$APK_DIR" && mkdir -p "$APK_DIR/lib/arm64-v8a"
    cp "$OUT_SO" "$APK_DIR/lib/arm64-v8a/lib${LIB_NAME}.so"
    MANIFEST="$DIR/android/app/src/main/AndroidManifest.xml"
    if [ "$MODE" = "vulkan" ]; then
        MANIFEST="$TMP/AndroidManifest.xml"
        sed 's/strata_native/strata_vulkan/g' "$DIR/android/app/src/main/AndroidManifest.xml" > "$MANIFEST"
    fi
    aapt2 link -o "$APK_DIR/unaligned.apk" -I "$ANDROID_JAR" --manifest "$MANIFEST"
    (cd "$APK_DIR" && zip -0 -u unaligned.apk "lib/arm64-v8a/lib${LIB_NAME}.so")
    zipalign -f -P 16 4 "$APK_DIR/unaligned.apk" "$APK_DIR/aligned.apk"
    if [ ! -f "$APK_DIR/debug.keystore" ]; then
        keytool -genkeypair -keystore "$APK_DIR/debug.keystore" -storepass android -keypass android \
            -alias debug -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=STRATA" >/dev/null 2>&1
    fi
    apksigner sign --ks "$APK_DIR/debug.keystore" --ks-pass pass:android --out "$ROOT/build/${LIB_NAME}.apk" "$APK_DIR/aligned.apk"
    echo "Signed zero-Gradle/zero-Kotlin/zero-DEX APK: $ROOT/build/${LIB_NAME}.apk"
else
    echo "Note: aapt2/zipalign/apksigner or ANDROID_JAR not found; skipped APK packaging."
    echo "When Android build-tools are installed, run:"
    echo "  ANDROID_JAR=/path/to/android.jar ./examples/android_ui/build_app.sh$([ "$MODE" = "vulkan" ] && printf ' --vulkan')"
fi
