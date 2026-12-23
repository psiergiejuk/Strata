#!/usr/bin/env sh
# STRATA SUEF v1 (Universal Executable) Linux binfmt_misc installer.
# Enables running universal STRATA binaries (PE32+ with STRATA\x01\x00 at offset 0x40
# + Linux ELF64 overlay) directly via `./app.exe` on Linux without affecting Wine/.exe.
#
# Usage:
#   ./scripts/install-binfmt.sh            # install & register binfmt_misc (once per system)
#   ./scripts/install-binfmt.sh --uninstall # remove binfmt_misc registration and launcher
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"
STRATA_BIN="${STRATA_BIN:-$REPO_ROOT/strata}"
LAUNCHER="/usr/local/bin/strata-exec"
BINFMT_CONF="/etc/binfmt.d/zz-strata.conf"
OLD_BINFMT_CONF="/etc/binfmt.d/strata.conf"
BINFMT_RULE=':strata:M:64:STRATA\x01\x00::/usr/local/bin/strata-exec:'

if [ "$(uname -s)" != "Linux" ]; then
    echo "error: binfmt_misc is only available on Linux" >&2
    exit 1
fi

if [ "${1:-}" = "--uninstall" ]; then
    echo "Removing STRATA SUEF binfmt_misc registration..."
    if [ -e /proc/sys/fs/binfmt_misc/strata ]; then
        printf '%s\n' '-1' | sudo tee /proc/sys/fs/binfmt_misc/strata > /dev/null
    fi
    sudo rm -f "$BINFMT_CONF" "$OLD_BINFMT_CONF" "$LAUNCHER"
    if command -v systemctl >/dev/null 2>&1; then
        sudo systemctl restart systemd-binfmt 2>/dev/null || true
    fi
    echo "Uninstalled STRATA SUEF binfmt_misc handler."
    exit 0
fi

if [ ! -x "$STRATA_BIN" ]; then
    echo "error: STRATA CLI not found or not executable at: $STRATA_BIN" >&2
    exit 1
fi

echo "1/3 Building & installing native zero-Python SUEF loader -> $LAUNCHER"
TMP_LOADER="$(mktemp /tmp/strata-exec.XXXXXX)"
trap 'rm -f "$TMP_LOADER"' EXIT
"$STRATA_BIN" build "$REPO_ROOT/tools/strata_exec.core" -o "$TMP_LOADER"
sudo install -m 755 "$TMP_LOADER" "$LAUNCHER"

echo "2/3 Writing persistent binfmt_misc rule -> $BINFMT_CONF (loads after wine.conf -> higher priority)"
sudo mkdir -p /etc/binfmt.d
sudo rm -f "$OLD_BINFMT_CONF"
printf '%s\n' "$BINFMT_RULE" | sudo tee "$BINFMT_CONF" > /dev/null

echo "3/3 Activating binfmt_misc rule in Linux kernel"
if [ -e /proc/sys/fs/binfmt_misc/strata ]; then
    printf '%s\n' '-1' | sudo tee /proc/sys/fs/binfmt_misc/strata > /dev/null || true
fi
if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files systemd-binfmt.service >/dev/null 2>&1; then
    sudo systemctl restart systemd-binfmt
elif [ -w /proc/sys/fs/binfmt_misc/register ] || sudo test -e /proc/sys/fs/binfmt_misc/register; then
    printf '%s\n' "$BINFMT_RULE" | sudo tee /proc/sys/fs/binfmt_misc/register > /dev/null
else
    echo "warning: /proc/sys/fs/binfmt_misc/register not mounted; reboot or mount binfmt_misc to activate." >&2
fi

if [ -r /proc/sys/fs/binfmt_misc/strata ]; then
    echo "OK — STRATA SUEF v1 registered in Linux kernel:"
    cat /proc/sys/fs/binfmt_misc/strata
else
    echo "Installed $BINFMT_CONF and $LAUNCHER."
fi

echo ""
echo "Now you can build and run universal binaries directly with ./ :"
echo "  ./strata build --target universal-x86_64 examples/ui_notes_app.core -o strata_notes.exe"
echo "  ./strata_notes.exe"
