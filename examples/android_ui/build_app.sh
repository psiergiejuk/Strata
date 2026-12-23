#!/bin/sh
# Zero-Kotlin, zero-Java, zero-Gradle, zero-NDK Android NativeActivity builder.
# Builds libstrata_native.so (EM_AARCH64=183, ET_DYN, strict W^X, 64 KB align)
# directly from pure STRATA, verifies its dynamic ABI with readelf, and packages
# a signed APK with aapt2 + zipalign + apksigner when Android build-tools exist.
set -eu

DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT="$(CDPATH= cd -- "$DIR/../.." && pwd)"
OUT_SO="${1:-$ROOT/build/libstrata_native.so}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

"$ROOT/build/strata" build "$DIR/native_bridge.core" -o "$TMP/gen_so"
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
printf '%s\n' "$DY" | grep -q '\[libstrata_native.so\]'
printf '%s\n' "$DY" | grep -q 'BIND_NOW'
! printf '%s\n' "$DY" | grep -qE 'TEXTREL|libc\.so'
printf '%s\n' "$DR" | grep -q '0000000200c0'
printf '%s\n' "$DR" | grep -q 'R_AARCH64_GLOB_DA'
grep -aq 'ANativeActivity_onCreate' "$OUT_SO"
echo "Verified Android ET_DYN shared library: $OUT_SO"

# Optional zero-Gradle APK packaging (requires Android SDK build-tools in PATH)
if command -v aapt2 >/dev/null 2>&1 && command -v zipalign >/dev/null 2>&1 && command -v apksigner >/dev/null 2>&1 && [ -n "${ANDROID_JAR:-}" ]; then
    APK_DIR="$ROOT/build/android_native_apk"
    rm -rf "$APK_DIR" && mkdir -p "$APK_DIR/lib/arm64-v8a"
    cp "$OUT_SO" "$APK_DIR/lib/arm64-v8a/libstrata_native.so"
    aapt2 link -o "$APK_DIR/unaligned.apk" -I "$ANDROID_JAR" --manifest "$DIR/android/app/src/main/AndroidManifest.xml"
    (cd "$APK_DIR" && zip -0 -u unaligned.apk lib/arm64-v8a/libstrata_native.so)
    zipalign -f -P 16 4 "$APK_DIR/unaligned.apk" "$APK_DIR/aligned.apk"
    if [ ! -f "$APK_DIR/debug.keystore" ]; then
        keytool -genkeypair -keystore "$APK_DIR/debug.keystore" -storepass android -keypass android \
            -alias debug -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=STRATA" >/dev/null 2>&1
    fi
    apksigner sign --ks "$APK_DIR/debug.keystore" --ks-pass pass:android --out "$ROOT/build/strata-native.apk" "$APK_DIR/aligned.apk"
    echo "Signed zero-Gradle/zero-Kotlin/zero-DEX APK: $ROOT/build/strata-native.apk"
else
    echo "Note: aapt2/zipalign/apksigner or ANDROID_JAR not found; skipped APK packaging."
    echo "When Android build-tools are installed, run:"
    echo "  ANDROID_JAR=/path/to/android.jar ./examples/android_ui/build_app.sh"
fi
