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
# Android 7+ Bionic linker64 rules (linker/linker_phdr.cpp):
# e_shnum > 0, e_shentsize == 64, e_shstrndx != 0, e_shoff > 0 & 8B-aligned,
# SHT_DYNAMIC matching PT_DYNAMIC offset/size with sh_link -> .dynstr,
# SHT_DYNSYM with sh_link -> .dynstr, clean dynamic relocations & exported symbol.
printf '%s\n' "$EH" | grep -qE 'Size of section headers:[[:space:]]+64 \(bytes\)'
SH_NUM="$(printf '%s\n' "$EH" | awk '/Number of section headers:/{print $5}')"
SH_STR="$(printf '%s\n' "$EH" | awk '/Section header string table index:/{print $6}')"
SH_OFF="$(printf '%s\n' "$EH" | awk '/Start of section headers:/{print $5}')"
test "${SH_NUM:-0}" -ge 10
test "${SH_STR:-0}" -ne 0
test "${SH_OFF:-0}" -gt 0
test "$((SH_OFF % 8))" -eq 0
SH="$(readelf -SW "$OUT_SO")"
printf '%s\n' "$SH" | grep -qE '\.dynamic[[:space:]]+DYNAMIC'
printf '%s\n' "$SH" | grep -qE '\.dynsym[[:space:]]+DYNSYM'
printf '%s\n' "$SH" | grep -qE '\.dynstr[[:space:]]+STRTAB'
printf '%s\n' "$SH" | grep -qE '\.shstrtab[[:space:]]+STRTAB'
PT_DYN_OFF="$(printf '%s\n' "$PH" | awk '/^[[:space:]]*DYNAMIC/{print $2}')"
PT_DYN_SZ="$(printf '%s\n' "$PH" | awk '/^[[:space:]]*DYNAMIC/{print $5}')"
SH_DYN_OFF="0x$(printf '%s\n' "$SH" | awk '/\.dynamic/{sub(/^[[:space:]]*\[[[:space:]]*[0-9]+\][[:space:]]+/,""); print $4}')"
SH_DYN_SZ="0x$(printf '%s\n' "$SH" | awk '/\.dynamic/{sub(/^[[:space:]]*\[[[:space:]]*[0-9]+\][[:space:]]+/,""); print $5}')"
test "$((PT_DYN_OFF))" -eq "$((SH_DYN_OFF))"
test "$((PT_DYN_SZ))" -eq "$((SH_DYN_SZ))"
# Check sh_link indices: .dynamic -> .dynstr (STRTAB) and .dynsym -> .dynstr (STRTAB)
STRTAB_IDX="$(printf '%s\n' "$SH" | awk '/\.dynstr[[:space:]]+STRTAB/{gsub(/[\[\]]/,""); print $1}')"
DYN_LINK="$(printf '%s\n' "$SH" | awk '/\.dynamic/{sub(/^[[:space:]]*\[[[:space:]]*[0-9]+\][[:space:]]+/,""); print $8}')"
SYM_LINK="$(printf '%s\n' "$SH" | awk '/\.dynsym/{sub(/^[[:space:]]*\[[[:space:]]*[0-9]+\][[:space:]]+/,""); print $8}')"
test -n "$STRTAB_IDX" && test "$DYN_LINK" -eq "$STRTAB_IDX" && test "$SYM_LINK" -eq "$STRTAB_IDX"
readelf -rW --use-dynamic "$OUT_SO" | grep -q 'ANativeActivity_onCreate\|R_AARCH64_GLOB_DAT'
! (readelf -rW --use-dynamic "$OUT_SO" 2>&1 | grep -q 'bad symbol index')
readelf --dyn-syms -W "$OUT_SO" | grep -qE 'FUNC[[:space:]]+GLOBAL[[:space:]]+DEFAULT[[:space:]]+1[[:space:]]+ANativeActivity_onCreate'
grep -aq 'ANativeActivity_onCreate' "$OUT_SO"
echo "Verified Android ET_DYN shared library (Bionic linker64 rules OK): $OUT_SO"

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
    zipalign -c -P 16 4 "$APK_DIR/aligned.apk"
    if command -v unzip >/dev/null 2>&1; then
        unzip -v "$APK_DIR/aligned.apk" | grep "lib/arm64-v8a/lib${LIB_NAME}.so" | grep -q 'Stored'
    fi
    if [ ! -f "$APK_DIR/debug.keystore" ]; then
        keytool -genkeypair -keystore "$APK_DIR/debug.keystore" -storepass android -keypass android \
            -alias debug -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=STRATA" >/dev/null 2>&1
    fi
    apksigner sign --ks "$APK_DIR/debug.keystore" --ks-pass pass:android --out "$ROOT/build/${LIB_NAME}.apk" "$APK_DIR/aligned.apk"
    apksigner verify "$ROOT/build/${LIB_NAME}.apk"
    echo "Signed zero-Gradle/zero-Kotlin/zero-DEX APK: $ROOT/build/${LIB_NAME}.apk"
else
    echo "Note: aapt2/zipalign/apksigner or ANDROID_JAR not found; skipped APK packaging."
    echo "When Android build-tools are installed, run:"
    echo "  ANDROID_JAR=/path/to/android.jar ./examples/android_ui/build_app.sh$([ "$MODE" = "vulkan" ] && printf ' --vulkan')"
fi
