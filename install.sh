#!/usr/bin/env sh
# STRATA native compiler (stratac) installer for Linux x86-64
# Usage: curl -fsSL https://raw.githubusercontent.com/psiergiejuk/Strata/main/install.sh | sh
set -eu

REPO="psiergiejuk/Strata"
INSTALL_DIR="${STRATA_INSTALL_DIR:-$HOME/.local/bin}"
BIN_NAME="stratac"

ARCH="$(uname -m)"
OS="$(uname -s)"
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
