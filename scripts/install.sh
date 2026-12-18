#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UDEV_RULE_SRC="$REPO_ROOT/deploy/60-g9n9n-remote.rules"
UDEV_RULE_DST="/etc/udev/rules.d/60-g9n9n-remote.rules"
SYSTEMD_USER_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
LOCAL_BIN_DIR="$HOME/.local/bin"
APPLICATIONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
VENV_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/g9n9n-remote/venv"

info() {
    printf '[g9n9n-remote] %s\n' "$*"
}

warn() {
    printf '[g9n9n-remote] WARNING: %s\n' "$*" >&2
}

require_cmd() {
    if ! command -v "$1" >/dev/null 2>&1; then
        printf '[g9n9n-remote] ERROR: required command not found: %s\n' "$1" >&2
        exit 1
    fi
}

require_cmd python3
require_cmd systemctl

info "Loading uinput kernel module and enabling persistence on boot..."
sudo modprobe uinput
printf 'uinput\n' | sudo tee /etc/modules-load.d/uinput.conf >/dev/null

info "Installing udev rules (requires sudo)..."
sudo rm -f /etc/udev/rules.d/99-g9n9n-remote.rules
sudo install -m 0644 "$UDEV_RULE_SRC" "$UDEV_RULE_DST"
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=input --subsystem-match=misc

CURRENT_USER="${USER:-$(id -un)}"
if ! id -nG "$CURRENT_USER" | grep -qw input; then
    warn "User '$CURRENT_USER' is not in the 'input' group. uaccess grants access in active desktop sessions, or run: sudo usermod -aG input $CURRENT_USER"
fi

mkdir -p "$LOCAL_BIN_DIR"

if command -v pipx >/dev/null 2>&1; then
    info "Installing g9n9n-remote with pipx..."
    pipx install --force "$REPO_ROOT"
else
    info "Installing g9n9n-remote into dedicated venv ($VENV_DIR)..."
    python3 -m venv --system-site-packages "$VENV_DIR"
    "$VENV_DIR/bin/pip" install --upgrade pip
    "$VENV_DIR/bin/pip" install "$REPO_ROOT"
    ln -sf "$VENV_DIR/bin/g9n9n-remote" "$LOCAL_BIN_DIR/g9n9n-remote"
    ln -sf "$VENV_DIR/bin/g9n9n-remote-ui" "$LOCAL_BIN_DIR/g9n9n-remote-ui"
fi

info "Installing desktop entry into $APPLICATIONS_DIR..."
mkdir -p "$APPLICATIONS_DIR"
install -m 0644 "$REPO_ROOT/deploy/g9n9n-remote-ui.desktop" "$APPLICATIONS_DIR/g9n9n-remote-ui.desktop"
ICONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
mkdir -p "$ICONS_DIR"
install -m 0644 "$REPO_ROOT/g9n9n_remote/assets/g9n9n-remote.svg" "$ICONS_DIR/g9n9n-remote.svg"

info "Installing systemd --user service units into $SYSTEMD_USER_DIR..."
mkdir -p "$SYSTEMD_USER_DIR"
install -m 0644 "$REPO_ROOT/deploy/g9n9n-remote.service" "$SYSTEMD_USER_DIR/g9n9n-remote.service"
install -m 0644 "$REPO_ROOT/deploy/atvvoice.service" "$SYSTEMD_USER_DIR/atvvoice.service"

systemctl --user daemon-reload
info "Enabling and starting g9n9n-remote.service..."
systemctl --user enable --now g9n9n-remote.service

if [[ ! -x "$LOCAL_BIN_DIR/atvvoice" ]]; then
    if [[ "${AUTO_INSTALL_ATVVOICE:-0}" == "1" ]]; then
        info "Installing b0o/ATVVoice via install-atvvoice.sh..."
        "$REPO_ROOT/scripts/install-atvvoice.sh"
    elif [[ -t 0 ]]; then
        read -r -p "[g9n9n-remote] b0o/ATVVoice not found at $LOCAL_BIN_DIR/atvvoice. Install now? [y/N] " _reply
        if [[ "$_reply" =~ ^[Yy]$ ]]; then
            "$REPO_ROOT/scripts/install-atvvoice.sh"
        fi
    fi
fi

if [[ -x "$LOCAL_BIN_DIR/atvvoice" ]]; then
    info "Found $LOCAL_BIN_DIR/atvvoice; enabling atvvoice.service..."
    systemctl --user enable --now atvvoice.service
else
    warn "$LOCAL_BIN_DIR/atvvoice not found."
    info "Install b0o/ATVVoice via ./scripts/install-atvvoice.sh, set G9N9N_MAC in ~/.config/atvvoice/env, then run:"
    info "  systemctl --user enable --now atvvoice.service"
fi

info "Installation complete. Check status with: systemctl --user status g9n9n-remote.service"
