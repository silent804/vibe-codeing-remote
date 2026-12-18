#!/usr/bin/env bash
set -euo pipefail
umask 022

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="${DIST_DIR:-$REPO_ROOT/dist}"

if [[ $# -ge 1 && -n "$1" ]]; then
    VERSION="$1"
elif [[ -n "${VERSION:-}" ]]; then
    VERSION="$VERSION"
else
    VERSION="$(python3 -c 'import pathlib, sys, tomllib; print(tomllib.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))["project"]["version"])' "$REPO_ROOT/pyproject.toml")"
fi

VERSION="${VERSION#v}"
PKG_NAME="g9n9n-remote"
ARCH="all"
DEB_PATH="$DIST_DIR/${PKG_NAME}_${VERSION}_${ARCH}.deb"

STAGE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/g9n9n-deb.XXXXXX")"
trap 'rm -rf "$STAGE_DIR"' EXIT

PKG_ROOT="$STAGE_DIR/pkg"
mkdir -p \
    "$PKG_ROOT/DEBIAN" \
    "$PKG_ROOT/usr/lib/python3/dist-packages/g9n9n_remote" \
    "$PKG_ROOT/usr/bin" \
    "$PKG_ROOT/lib/udev/rules.d" \
    "$PKG_ROOT/usr/lib/systemd/user" \
    "$PKG_ROOT/usr/share/applications" \
    "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps" \
    "$PKG_ROOT/etc/xdg/autostart"
chmod 0755 "$PKG_ROOT/DEBIAN"

cat > "$PKG_ROOT/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Depends: python3, python3-evdev, python3-gi, gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1, wl-clipboard, libnotify-bin, pipewire-bin, psmisc
Maintainer: g9n9n-remote maintainers <maintainers@example.com>
Description: G9N9N Chromecast Voice Remote controller and Control Center
 Evdev/UInput key mapper, PipeWire microphone switcher, GNOME tray icon,
 and local Web Control Center for the G9N9N Chromecast Voice Remote.
EOF

cat > "$PKG_ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e

udevadm control --reload-rules && udevadm trigger --subsystem-match=input --subsystem-match=misc || true
modprobe uinput || true
EOF
chmod 0755 "$PKG_ROOT/DEBIAN/postinst"

# Copy Python package without bytecode caches
cp -R "$REPO_ROOT/g9n9n_remote/." "$PKG_ROOT/usr/lib/python3/dist-packages/g9n9n_remote/"
find "$PKG_ROOT/usr/lib/python3/dist-packages/g9n9n_remote" -type d -name '__pycache__' -exec rm -rf {} +
find "$PKG_ROOT/usr/lib/python3/dist-packages/g9n9n_remote" -type f -name '*.py[co]' -delete

cat > "$PKG_ROOT/usr/bin/g9n9n-remote" <<'EOF'
#!/bin/sh
exec python3 -m g9n9n_remote "$@"
EOF
chmod 0755 "$PKG_ROOT/usr/bin/g9n9n-remote"

cat > "$PKG_ROOT/usr/bin/g9n9n-remote-ui" <<'EOF'
#!/bin/sh
exec python3 -m g9n9n_remote.tray "$@"
EOF
chmod 0755 "$PKG_ROOT/usr/bin/g9n9n-remote-ui"

install -m 0644 "$REPO_ROOT/deploy/60-g9n9n-remote.rules" "$PKG_ROOT/lib/udev/rules.d/60-g9n9n-remote.rules"
sed 's|ExecStart=%h/.local/bin/g9n9n-remote|ExecStart=/usr/bin/g9n9n-remote|' \
    "$REPO_ROOT/deploy/g9n9n-remote.service" > "$PKG_ROOT/usr/lib/systemd/user/g9n9n-remote.service"
chmod 0644 "$PKG_ROOT/usr/lib/systemd/user/g9n9n-remote.service"
install -m 0644 "$REPO_ROOT/deploy/atvvoice.service" "$PKG_ROOT/usr/lib/systemd/user/atvvoice.service"
install -m 0644 "$REPO_ROOT/deploy/g9n9n-remote-ui.desktop" "$PKG_ROOT/usr/share/applications/g9n9n-remote-ui.desktop"
install -m 0644 "$REPO_ROOT/g9n9n_remote/assets/g9n9n-remote.svg" "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/g9n9n-remote.svg"
sed 's|^Exec=g9n9n-remote-ui.*|Exec=/usr/bin/g9n9n-remote-ui --no-browser|' \
    "$REPO_ROOT/deploy/g9n9n-remote-ui.desktop" > "$PKG_ROOT/etc/xdg/autostart/g9n9n-remote-ui.desktop"
chmod 0644 "$PKG_ROOT/etc/xdg/autostart/g9n9n-remote-ui.desktop"

mkdir -p "$DIST_DIR"
dpkg-deb --build --root-owner-group "$PKG_ROOT" "$DEB_PATH"
printf '[build-deb] Built %s\n' "$DEB_PATH"
