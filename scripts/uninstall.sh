#!/usr/bin/env bash
set -euo pipefail

SYSTEMD_USER_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
LOCAL_BIN_DIR="$HOME/.local/bin"
APPLICATIONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/g9n9n-remote"
VENV_DIR="$DATA_DIR/venv"
UDEV_RULE_DST="/etc/udev/rules.d/60-g9n9n-remote.rules"

info() {
    printf '[g9n9n-remote-uninstall] %s\n' "$*"
}

if command -v systemctl >/dev/null 2>&1; then
    info "Stopping and disabling user systemd services..."
    systemctl --user disable --now g9n9n-remote.service || true
    systemctl --user disable --now atvvoice.service || true
fi

info "Removing user systemd service files..."
rm -f "$SYSTEMD_USER_DIR/g9n9n-remote.service" "$SYSTEMD_USER_DIR/atvvoice.service"
if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || true
fi

info "Removing desktop launcher, autostart, and icon..."
rm -f \
    "$APPLICATIONS_DIR/g9n9n-remote-ui.desktop" \
    "$AUTOSTART_DIR/g9n9n-remote-ui.desktop" \
    "$ICONS_DIR/g9n9n-remote.svg"
pkill -f "g9n9n-remote-ui" >/dev/null 2>&1 || true

info "Removing binaries in $LOCAL_BIN_DIR..."
rm -f "$LOCAL_BIN_DIR/g9n9n-remote" "$LOCAL_BIN_DIR/g9n9n-remote-ui"

if command -v pipx >/dev/null 2>&1; then
    pipx uninstall g9n9n-remote >/dev/null 2>&1 || true
fi

if [[ -d "$VENV_DIR" ]]; then
    info "Removing virtual environment at $VENV_DIR..."
    rm -rf "$VENV_DIR"
    rmdir "$DATA_DIR" 2>/dev/null || true
fi

info "Removing udev rules (requires sudo)..."
sudo rm -f "$UDEV_RULE_DST"
sudo udevadm control --reload-rules || true

info "Uninstall complete."
