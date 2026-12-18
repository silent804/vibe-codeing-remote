# G9N9N Vibe Coding Remote (`g9n9n-remote`)

Use a **Chromecast Voice Remote (G9N9N)** (`18d1:9450`) as a one-handed Linux controller and push-to-talk voice input device for **Vibe Coding** with terminal AI tools (`claude`, `opencode`, `agy`) on `ubuntu:GNOME` + Wayland + PipeWire.

## Architecture Overview

```text
  G9N9N Remote (BLE 18d1:9450)
   ├── BLE GATT (ATVV / IMA-ADPCM) ──▶ b0o/ATVVoice ──▶ PipeWire Virtual Mic ──▶ Hex (~/.local/bin/hex)
   └── BLE HID (/dev/input/event*) ──▶ g9n9n-remote (evdev grab + KeyMapper) ──▶ /dev/uinput Virtual Keyboard
```

1. **ATVVoice (`b0o/ATVVoice`)**: Independent Rust background service that handles Google's proprietary BLE ATVV handshake and IMA-ADPCM audio decoding, exposing the G9N9N microphone as a standard PipeWire virtual input source.
2. **Key Mapper Daemon (`g9n9n-remote`)**: Python daemon that exclusively grabs (`evdev.InputDevice.grab()`) the G9N9N HID node, translates events through a pure state machine (`g9n9n_remote.mapper.KeyMapper`), emits mapped keys and modifier combos via `/dev/uinput`, releases held keys cleanly on exit, and automatically reconnects when the remote sleeps/disconnects.
3. **Control Center (`g9n9n-remote-ui`)**: GNOME system tray icon (`AyatanaAppIndicator3`) and local Web Control Center (`http://127.0.0.1:8765`) for configuring `AppConfig`, switching PipeWire microphones, editing button mappings, and viewing service diagnostics/logs.
4. **Hex (`~/.local/bin/hex`)**: Local offline speech-to-text tool triggered by the global hotkey `Ctrl+Alt+Space`, recording from the PipeWire default microphone and pasting transcribed text into the focused window.

## G9N9N Button Mapping

Defined in `g9n9n_remote/mapper.py` (`DEFAULT_KEY_MAP` and `KeyMapper` Back state machine with `DEFAULT_LONG_PRESS_THRESHOLD = 0.5`s):

| G9N9N Button | Raw Linux Keycode(s) | Emitted Action | Vibe Coding Use Case |
| --- | --- | --- | --- |
| **Voice / Assistant** | `KEY_ASSISTANT`, `KEY_SEARCH`, `KEY_VOICECOMMAND` | Hold/Release `Ctrl+Alt+Space` | Push-to-talk **Hex** voice dictation |
| **D-pad** | `KEY_UP`, `KEY_DOWN`, `KEY_LEFT`, `KEY_RIGHT` | `Up` / `Down` / `Left` / `Right` | Browse prompt history & permission menus |
| **OK / Select** | `KEY_SELECT`, `KEY_ENTER` | `Enter` | Submit prompt / confirm selection |
| **Back (short press < 0.5s)** | `KEY_BACK` | `Esc` | Dismiss dialog / exit interactive mode |
| **Back (long press >= 0.5s)** | `KEY_BACK` | `Ctrl+C` | Interrupt runaway generation or command |
| **Mute** | `KEY_MUTE` | `Ctrl+C` | Instant interrupt (`SIGINT`) |
| **Home** | `KEY_HOMEPAGE`, `KEY_HOME` | `Shift+Tab` | Toggle planning / auto-accept mode |
| **YouTube** | `KEY_MACRO1`, `KEY_WWW`, `KEY_PROG1` | `Alt+Tab` | Switch between terminal and editor/browser |
| **Netflix** | `KEY_MACRO2`, `KEY_MEDIA`, `KEY_PROG2` | `Ctrl+U` | Clear current terminal input line |
| **Input** | `KEY_TV` | Mic Switcher (`wpctl`) | Toggle PipeWire default mic (`Chromecast Remote` <-> built-in mic) |
| **Volume + / -** | `KEY_VOLUMEUP` / `KEY_VOLUMEDOWN` | `PageUp` / `PageDown` | Scroll long AI output in terminal |

## Setup & Verification Guide

### 1. Pair G9N9N over Bluetooth

Put the G9N9N remote into pairing mode (hold **Back** + **Home** until the LED pulses), then pair and trust it with `bluetoothctl`:

```bash
bluetoothctl
scan on
# Wait for "Chromecast Remote" (e.g. 70:4f:08:22:19:86)
pair 70:4f:08:22:19:86
trust 70:4f:08:22:19:86
connect 70:4f:08:22:19:86
quit
```

Verify the HID input device appears:

```bash
grep -E 'Name|Vendor|Product' /proc/bus/input/devices | grep -A1 -i chromecast
```

### 2. Install `b0o/ATVVoice`

Install [b0o/ATVVoice](https://github.com/b0o/ATVVoice) (Rust/Cargo) and place or symlink the binary at `~/.local/bin/atvvoice`:

```bash
cargo install --git https://github.com/b0o/ATVVoice
ln -sf ~/.cargo/bin/atvvoice ~/.local/bin/atvvoice
```

Configure your remote's Bluetooth MAC address in `~/.config/atvvoice/env`:

```bash
mkdir -p ~/.config/atvvoice
printf 'G9N9N_MAC=70:4f:08:22:19:86\n' > ~/.config/atvvoice/env
```

### 3. Install `g9n9n-remote`, udev Rules, and systemd User Services

#### Option A: Debian / Ubuntu `.deb` Package (Recommended)

Build the `.deb` package locally (or download `g9n9n-remote_*_all.deb` from GitHub Releases) and install it with `apt`:

```bash
./scripts/build-deb.sh
sudo apt install ./dist/g9n9n-remote_*.deb
systemctl --user enable --now g9n9n-remote.service
```

#### Option B: Cross-Distro Installer Script

Run the installer from the repository root:

```bash
./scripts/install.sh
```

What `scripts/install.sh` does:
- Installs `deploy/60-g9n9n-remote.rules` to `/etc/udev/rules.d/60-g9n9n-remote.rules` (`uaccess` + `input` group permissions for `18d1:9450` and `/dev/uinput`).
- Loads the `uinput` kernel module and persists it in `/etc/modules-load.d/uinput.conf`.
- Installs `g9n9n-remote` via `pipx` (or a dedicated venv at `~/.local/share/g9n9n-remote/venv`) and exposes `~/.local/bin/g9n9n-remote` and `~/.local/bin/g9n9n-remote-ui`.
- Installs `deploy/g9n9n-remote-ui.desktop` into `~/.local/share/applications/`.
- Installs `deploy/g9n9n-remote.service` and `deploy/atvvoice.service` into `~/.config/systemd/user/`, reloads `systemd --user`, and enables `g9n9n-remote.service` (offering `./scripts/install-atvvoice.sh` if `~/.local/bin/atvvoice` is missing, or set `AUTO_INSTALL_ATVVOICE=1`).

Check service logs and status, or launch the Control Center:

```bash
systemctl --user status g9n9n-remote.service atvvoice.service
journalctl --user -u g9n9n-remote.service -f
g9n9n-remote-ui
```

To uninstall a script-based installation cleanly:

```bash
./scripts/uninstall.sh
```

### 4. Select the ATVVoice PipeWire Virtual Microphone

With `atvvoice.service` running and the remote awake, list PipeWire audio sources and set the ATVVoice virtual microphone as the default input:

```bash
wpctl status
# Locate the ATVVoice source ID under Audio -> Sources, then:
wpctl set-default <ATVVOICE_SOURCE_ID>
```

You can also select it in **GNOME Settings -> Sound -> Input** and verify the input level meter moves while holding the Voice button.

### 5. Configure Hex (`Ctrl+Alt+Space`) and Verify End-to-End

1. Open **Hex** (`~/.local/bin/hex`) and set its global push-to-talk hotkey to **`Ctrl+Alt+Space`**.
2. Focus a terminal running `claude`, `opencode`, or `agy`.
3. Hold the **Voice** button on the G9N9N remote, speak a prompt, and release — Hex should transcribe and paste the text into the terminal.
4. Press **OK** (`Enter`) to submit, **D-pad** to navigate, **Home** (`Shift+Tab`) to switch modes, **Back** short press (`Esc`) to dismiss, or **Back** long press / **Mute** (`Ctrl+C`) to interrupt.

## Running Unit Tests

All unit tests use only the Python standard library (`unittest`):

```bash
python3 -m unittest discover -s tests -v
```
