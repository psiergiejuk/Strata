#!/usr/bin/env sh
# STRATA native compiler (stratac) installer for Linux x86-64
# Usage: curl -fsSL https://raw.githubusercontent.com/psiergiejuk/Strata/main/install.sh | sh
set -eu

REPO="psiergiejuk/Strata"
INSTALL_DIR="${STRATA_INSTALL_DIR:-$HOME/.local/bin}"
BIN_NAME="stratac"

ARCH="$(uname -m)"
OS="$(uname -s)"
KERNEL_O="$(uname -o 2>/dev/null || true)"
IS_ANDROID=0
if [ "$KERNEL_O" = "Android" ] || [ -n "${ANDROID_ROOT:-}" ] || [ -n "${TERMUX_VERSION:-}" ]; then
    IS_ANDROID=1
fi
if [ "$IS_ANDROID" -eq 1 ]; then
    echo "note: Android/Termux detected ($OS $ARCH)." >&2
    echo "note: prebuilt STRATA compiler releases currently target linux-x86_64." >&2
    echo "note: cross-compile user binaries from x86_64 Linux or CI with:" >&2
    echo "      ./strata build --target android-arm64 app.core -o app" >&2
    echo "      and run them from Termux \$HOME/\$PREFIX (not /sdcard, which is mounted noexec)." >&2
    exit 1
fi
if [ "$OS" != "Linux" ] || [ "$ARCH" != "x86_64" ]; then
    echo "error: STRATA native binaries currently target Linux x86_64 (detected: $OS $ARCH)" >&2
    exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

BASE_URL="https://github.com/$REPO/releases/latest/download"
BIN_ASSET="stratac-linux-x86_64"
echo "Downloading STRATA native compiler from $BASE_URL/$BIN_ASSET ..."
curl -fsSL "$BASE_URL/$BIN_ASSET" -o "$TMP_DIR/$BIN_ASSET"
curl -fsSL "$BASE_URL/SHA256SUMS.txt" -o "$TMP_DIR/SHA256SUMS.txt"

if command -v sha256sum >/dev/null 2>&1; then
    echo "Verifying SHA-256 checksum ..."
    (cd "$TMP_DIR" && grep "  $BIN_ASSET$" SHA256SUMS.txt | sha256sum -c -)
else
    echo "error: sha256sum is required to verify download integrity" >&2
    exit 1
fi

mkdir -p "$INSTALL_DIR"
mv "$TMP_DIR/$BIN_ASSET" "$INSTALL_DIR/$BIN_NAME"
chmod +x "$INSTALL_DIR/$BIN_NAME"

echo "Installed verified $BIN_NAME to $INSTALL_DIR/$BIN_NAME"
echo "Make sure $INSTALL_DIR is in your PATH, then run: stratac <input.core> <output_bin>"
echo ""
echo "NOTE: this installs the compiler ONLY - there is no 'strata' CLI, no std/*.core and no"
echo "      project tooling (new/build/run/test/xray/verify/pkg) in this download. Commands from"
echo "      README/GETTING_STARTED need the full toolchain:"
echo "        git clone https://github.com/$REPO.git && cd Strata && make bootstrap"
echo "      For a full curl-based install, see docs/GETTING_STARTED.md section 2."
echo "NOTE: SHA256SUMS.txt comes from the same release as the binary, so it proves integrity,"
echo "      not authenticity. Verify the release signature out of band if you need authorship."
