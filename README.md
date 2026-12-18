# 🎮 G9N9N AI Coding Remote (`g9n9n-remote`)

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Ubuntu_GNOME-Wayland-E95420?style=for-the-badge&logo=ubuntu&logoColor=white" alt="Ubuntu GNOME Wayland" />
  <img src="https://img.shields.io/badge/Audio-PipeWire-1DB954?style=for-the-badge" alt="PipeWire" />
  <img src="https://img.shields.io/badge/Tests-171%20passing-10B981?style=for-the-badge" alt="171 tests passing" />
  <img src="https://img.shields.io/badge/Hardware-G9N9N%20BLE%2018d1%3A9450-38BDF8?style=for-the-badge" alt="G9N9N Hardware" />
</p>

<p align="center">
  <img src="docs/images/hero-banner.jpg" alt="G9N9N AI Coding Companion Cartoon Banner" width="100%" />
</p>

> **Your hands-free AI coding companion on Linux — talk to prompts, launch skills, and drive terminal agents with a Chromecast Voice Remote.**

Turn a **$20 Google Chromecast Voice Remote (G9N9N)** (`18d1:9450`) into a one-handed voice & command controller for **Claude Code**, **Codex CLI**, **OpenCode**, and **Antigravity** on `ubuntu:GNOME` + Wayland + PipeWire.

### ✨ Why Use G9N9N as Your AI Coding Companion?

- 🎙️ **Speak Prompts Naturally**: Push-to-talk offline dictation powered by **ATVVoice** + **Hex** (`Hold-to-Talk` or `Toggle` with `Auto-Reopen`).
- ⚡ **One-Tap AI Macros & Quick Command Palette**: Fire `/usage` or `/compact` in one press, or open a non-focus-stealing floating **Quick Command Palette** (`Pinned` / `Recent` / `All`) above your terminal.
- 🔍 **Voice-Search Any Skill**: Press **Voice** while the Palette is open to fuzzy-search dozens of installed skills via `hex dictation stop --print` — never mistype a kebab-case slash or `$` command again.
- 🧠 **Hex Vocabulary Sync & Global Prefix**: Auto-discovers your local AI CLI skills (including symlinks), syncs `"sounds like"` aliases to Hex, and switches globally between `/` and `$` syntax.
- 🎛️ **Control Center + Ubuntu Tray**: Manage bindings, dual-list Pinned skills, and mic switching (`Chromecast Remote` ↔ PC mic) from the Ubuntu top-bar icon or `http://127.0.0.1:8765`.

---

## 🏗️ Architecture Overview

```mermaid
flowchart LR
    R["🎮 G9N9N Remote<br/>(BLE 18d1:9450 / 0x0110)"]

    subgraph Audio["🎙️ BLE Voice Pipeline"]
        ATV["🦀 b0o/ATVVoice<br/>(atvvoice.service)"]
        PW["🔊 PipeWire Virtual Mic"]
        JW["👀 Journal Watcher<br/>(atvvoice_dbus.py)"]
        VC["🎛️ VoiceController"]
        HEX["🧠 Hex CLI<br/>(start / stop --print)"]
        R -->|ATVV ADPCM| ATV --> PW --> HEX
        ATV --> JW --> VC --> HEX
    end

    subgraph Input["⌨️ HID & Command Pipeline"]
        KM["🐍 Key Mapper Daemon<br/>(evdev + KeyMapper)"]
        UI["⌨️ /dev/uinput<br/>(Keys, Combos, Ctrl+Shift+V)"]
        WL["📋 wl-copy<br/>(Wayland Clipboard)"]
        MS["🎚️ wpctl<br/>(Mic Switcher)"]
        PS["💾 palette_state.json<br/>(Atomic IPC)"]
        R -->|BLE HID| KM
        KM --> UI
        KM --> WL
        KM --> MS
        KM --> PS
    end

    subgraph UILayer["🖥️ Control Center & Floating OSD"]
        OSD["🪟 GTK3 Floating OSD<br/>(Non-focus-stealing)"]
        TRAY["📌 GNOME Tray Icon<br/>(AyatanaAppIndicator3)"]
        WEB["🌐 Web Control Center<br/>(127.0.0.1:8765)"]
        PS --> OSD
        PS --> WEB
        TRAY --> WEB
    end

    style R fill:#1e293b,stroke:#38bdf8,stroke-width:2px,color:#f8fafc
    style ATV fill:#0f172a,stroke:#f59e0b,color:#fef3c7
    style HEX fill:#0f172a,stroke:#10b981,color:#d1fae5
    style KM fill:#0f172a,stroke:#38bdf8,color:#e0f2fe
    style OSD fill:#0f172a,stroke:#a78bfa,color:#ede9fe
    style WEB fill:#0f172a,stroke:#38bdf8,color:#e0f2fe
```

### 🔄 Voice Skill Search Flow (`Netflix → Voice → OK`)

```mermaid
sequenceDiagram
    actor User
    participant Remote as 🎮 G9N9N Remote
    participant Daemon as 🐍 g9n9n-remote
    participant OSD as 🪟 GTK3 OSD
    participant Hex as 🧠 Hex CLI
    participant Term as 💻 Terminal (Claude/Codex)

    User->>Remote: Press Netflix (open_palette)
    Remote->>Daemon: HID 589
    Daemon->>OSD: Write palette_state.json (is_open=true)
    Note over Term: Terminal keeps keyboard focus!
    User->>Remote: Hold Voice & say "grill me"
    Daemon->>OSD: Switch to All tab
    User->>Remote: Release Voice
    Daemon->>Hex: hex dictation stop --print
    Hex-->>Daemon: "grill me."
    Daemon->>OSD: Fuzzy match → ▶ /grill-me
    User->>Remote: Press OK
    Daemon->>Term: wl-copy "/grill-me" + Ctrl+Shift+V + Enter
```

### Core Components & Tech Stack

1. **`b0o/ATVVoice` (`~/.local/bin/atvvoice`, `atvvoice.service`)**: Rust BLE ATVV service that decodes IMA-ADPCM audio from the remote and exposes a PipeWire virtual microphone source. Because G9N9N `0x0110` sends voice button state over BLE ATVV rather than `/dev/input/event*`, `g9n9n_remote.atvvoice_dbus` watches `atvvoice.service` journal events to drive `VoiceController`.
2. **Key Mapper Daemon (`g9n9n_remote`, `g9n9n-remote.service`)**: Pure-stdlib Python daemon (with `evdev` isolated in `evdev_adapter.py`) that exclusively grabs the G9N9N HID input device, maps keys and combos via `KeyMapper`, executes `CommandMacro` payloads (`wl-copy` + `UInput` `Ctrl+Shift+V` + optional `Enter`), manages the `PaletteController` state machine, and reconnects automatically on sleep/disconnect.
3. **Control Center & Floating OSD (`g9n9n_remote.tray`, `g9n9n_remote.web_ui`, `g9n9n_remote.palette_osd`)**:
   - **GNOME System Tray (`AyatanaAppIndicator3`)**: Custom `g9n9n-remote-tray.svg` top-bar icon to open settings, switch microphones, or restart services.
   - **GTK3 Floating OSD (`WindowTypeHint.NOTIFICATION`)**: Non-focus-stealing overlay mirroring `palette_state.json` (`Pinned` / `Recent` / `All`) above your terminal, with a clickable `✕` close button and `Esc` fallback.
   - **Local Web Control Center (`http://127.0.0.1:8765`)**: Configures `AppConfig`, button mappings, **Global Skill Prefix**, **Pinned ↔ All Skills** dual-list shuttle, and one-click **Hex Vocabulary Sync**.
4. **Hex (`~/.local/bin/hex`)**: Local speech-to-text engine controlled via CLI (`hex dictation start/stop`, `hex dictation stop --print` when Command Palette is open, and `hex vocabulary add --sounds-like`) or global hotkey fallback (`Ctrl+Alt+Space`).

---

## Dependencies & Prerequisites

| Layer | Dependency | Purpose |
| --- | --- | --- |
| **Python Package** | `python3 >= 3.11`, `evdev` | Core daemon (`g9n9n_remote` uses stdlib only; `evdev` is the sole PyPI dependency) |
| **Wayland & Clipboard** | `wl-clipboard` (`wl-copy`), `/dev/uinput` | Safe pasting of `/usage`, `$skill`, and special characters into any terminal |
| **GTK3 OSD & Tray** | `python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-ayatanaappindicator3-0.1` | Floating Palette OSD and Ubuntu top-right tray icon |
| **Audio & Notifications** | `pipewire-bin` (`wpctl`), `libnotify-bin` (`notify-send`), `psmisc` | Mic switching between G9N9N and PC mic, OSD toast notifications |
| **External Binaries** | `Hex` (`~/.local/bin/hex`), `b0o/ATVVoice` (`~/.local/bin/atvvoice`) | Local STT engine and BLE ATVV microphone bridge |

---

## G9N9N Button Mapping & Usage

Defined in `g9n9n_remote/mapper.py` and customizable in the Control Center (`http://127.0.0.1:8765`):

| G9N9N Button | Keycode(s) | Default Action | Vibe Coding Use |
| --- | --- | --- | --- |
| **Voice / Assistant** | BLE ATVV (`0x0110`) / `KEY_SEARCH` | `Hex` dictation (`start`/`stop`) | Normal mode: dictate into terminal. **While Palette is open**: `stop --print` fuzzy-searches `All` skills without stealing focus |
| **D-pad** | `KEY_UP/DOWN/LEFT/RIGHT` | Arrow keys | Normal mode: navigate terminal. **In Palette**: move selection (hold to auto-repeat) & switch `Pinned` / `Recent` / `All` |
| **OK / Select** | `KEY_SELECT`, `KEY_ENTER` | `Enter` | Normal mode: submit. **In Palette**: paste & execute selected skill/macro |
| **Back (< 0.5s / >= 0.5s)** | `KEY_BACK` | `Esc` / `Ctrl+C` | Short press dismisses (or closes Palette); long press interrupts |
| **Mute** | `KEY_MUTE` | `Ctrl+C` | Instant `SIGINT` |
| **Home** | `KEY_HOMEPAGE`, `KEY_HOME` | `Shift+Tab` | Toggle planning / auto-accept mode |
| **YouTube** | `KEY_CAMERA_ACCESS_DISABLE` (`588`), `KEY_MACRO1`, `KEY_WWW`, `KEY_PROG1` | `Alt+Tab` | Switch windows (assignable to `open_palette` or `macro:<id>`) |
| **Netflix** | `KEY_CAMERA_ACCESS_TOGGLE` (`589`), `KEY_MACRO2`, `KEY_MEDIA`, `KEY_PROG2` | `Ctrl+U` (recommended: `open_palette`) | Open/close **Quick Command Palette** |
| **Input** | `KEY_TV` | `switch_mic` | Toggle PipeWire default mic (`Chromecast Remote` ↔ PC mic) |
| **Volume + / -** | `KEY_VOLUMEUP` / `KEY_VOLUMEDOWN` | `PageUp` / `PageDown` | Scroll terminal output |

### Quick Command Palette & Voice Skill Search Workflow

1. **Direct One-Button Macro**: Bind a button to `macro:usage` to immediately paste `/usage` + `Enter`.
2. **Browse Pinned / Recent / All**: Press your `open_palette` button (e.g. **Netflix**), use **↑/↓** (hold to scroll) and **←/→** across `Pinned`, `Recent`, and `All`, then press **OK** to execute or **Back** (or OSD `✕` / `Esc`) to cancel.
3. **Voice-Search Any Skill**: Press **Netflix** to open Palette → hold **Voice** and say `"ask matt"` or `"grill me"` → release **Voice** (`hex dictation stop --print` filters `All` automatically) → press **OK** to paste & run with your configured **Global Skill Prefix** (`Auto` / `/` / `$` / `none`).

---

## Setup & Installation

### 1. Pair G9N9N over Bluetooth

Hold **Back** + **Home** on the remote until the LED pulses, then pair and trust via `bluetoothctl`:

```bash
bluetoothctl
scan on
# Wait for "Chromecast Remote" (e.g. 70:4f:08:22:19:86)
pair 70:4f:08:22:19:86
trust 70:4f:08:22:19:86
connect 70:4f:08:22:19:86
quit
```

### 2. One-Click Installer (Recommended)

```bash
./scripts/install.sh
# Or include automatic ATVVoice installation:
AUTO_INSTALL_ATVVOICE=1 ./scripts/install.sh
```

`scripts/install.sh` automatically:
- Installs missing Ubuntu APT dependencies (`wl-clipboard`, `python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-ayatanaappindicator3-0.1`, `libnotify-bin`, `pipewire-bin`, `psmisc`).
- Loads `uinput` and installs `deploy/60-g9n9n-remote.rules`.
- Installs `g9n9n-remote` into `~/.local/share/g9n9n-remote/venv` (`--system-site-packages`) and links `g9n9n-remote` and `g9n9n-remote-ui` in `~/.local/bin/`.
- Installs systemd user services (`g9n9n-remote.service`, `atvvoice.service`), desktop launcher + custom SVG icon (`g9n9n-remote.svg`), and login autostart (`~/.config/autostart/g9n9n-remote-ui.desktop`).

To build a Debian/Ubuntu `.deb` package instead:

```bash
./scripts/build-deb.sh
sudo apt install ./dist/g9n9n-remote_*_all.deb
```

To uninstall:

```bash
./scripts/uninstall.sh
```

---

## Running Unit Tests

All unit tests use only the Python standard library (`unittest`) and require no hardware or display server:

```bash
python3 -m unittest discover -s tests -v
```
