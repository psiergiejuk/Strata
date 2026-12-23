#!/bin/sh
# Builds examples/android_ui/app.core as android-arm64 into jniLibs/arm64-v8a/libstrata_app.so
# (SELinux on Android 10-16 permits execve() from nativeLibraryDir, not writable filesDir.)
set -eu

DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT="$(CDPATH= cd -- "$DIR/../.." && pwd)"
OUT="$DIR/android/app/src/main/jniLibs/arm64-v8a/libstrata_app.so"

"$ROOT/scripts/android_build.sh" "$DIR/app.core" "$OUT"
echo "Packaged into APK native dir: $OUT"
echo "Next: cd examples/android_ui/android && ./gradlew assembleDebug && adb install -r app/build/outputs/apk/debug/app-debug.apk"
