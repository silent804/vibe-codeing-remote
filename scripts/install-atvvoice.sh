#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ATVVOICE_VERSION="${ATVVOICE_VERSION:-v0.2.0}"
LOCAL_BIN_DIR="$HOME/.local/bin"
SYSTEMD_USER_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
TARGET_BIN="$LOCAL_BIN_DIR/atvvoice"

info() {
    printf '[atvvoice-install] %s\n' "$*"
}

require_cmd() {
    if ! command -v "$1" >/dev/null 2>&1; then
        printf '[atvvoice-install] ERROR: required command not found: %s\n' "$1" >&2
        exit 1
    fi
}

require_cmd curl
require_cmd systemctl

ARCH="$(uname -m)"
case "$ARCH" in
    x86_64)
        ASSET="atvvoice-x86_64-linux"
        ;;
    aarch64|arm64)
        ASSET="atvvoice-aarch64-linux"
        ;;
    *)
        printf '[atvvoice-install] ERROR: unsupported architecture: %s\n' "$ARCH" >&2
        exit 1
        ;;
esac

DOWNLOAD_URL="https://github.com/b0o/ATVVoice/releases/download/${ATVVOICE_VERSION}/${ASSET}"

mkdir -p "$LOCAL_BIN_DIR" "$SYSTEMD_USER_DIR"

info "Downloading $ASSET ($ATVVOICE_VERSION) from GitHub Releases..."
TMP_BIN="$(mktemp "${TMPDIR:-/tmp}/atvvoice.XXXXXX")"
trap 'rm -f "$TMP_BIN"' EXIT

curl -fL "$DOWNLOAD_URL" -o "$TMP_BIN"
chmod +x "$TMP_BIN"
"$TMP_BIN" --help >/dev/null
mv "$TMP_BIN" "$TARGET_BIN"
trap - EXIT

info "Installed $TARGET_BIN"
info "Installing systemd --user unit to $SYSTEMD_USER_DIR/atvvoice.service..."
install -m 0644 "$REPO_ROOT/deploy/atvvoice.service" "$SYSTEMD_USER_DIR/atvvoice.service"

systemctl --user daemon-reload
info "Enabling and starting atvvoice.service..."
systemctl --user enable --now atvvoice.service

info "Done! Check status with: systemctl --user status atvvoice.service"
