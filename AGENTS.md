# AGENTS.md

Navigation pointers and environment facts for agents working on `g9n9n-remote`.

## Key Documents
- **Domain terminology**: [GLOSSARY.md](GLOSSARY.md)
- **Architecture decisions**: [docs/adr/](docs/adr/) (`0001`–`0006`)
- **Review standards**: [CODING_STANDARDS.md](CODING_STANDARDS.md)
- **Specs**: [docs/spec.md](docs/spec.md), [docs/spec-v2.md](docs/spec-v2.md), [docs/spec-v3.md](docs/spec-v3.md)

## Verification Commands
```bash
python3 scripts/check.py
bash -n scripts/*.sh
python3 -m unittest discover -s tests -v
```

## Module Map & Seams
- `g9n9n_remote/palette.py`: `PaletteController` modal seam (`handle_event`, `tick`, `on_voice_started`, `close`) + `palette_state.json` sync.
- `g9n9n_remote/hex_vocab.py`: `Hex` CLI adapter (`find_hex_binary`, `make_hex_voice_handler`, `sync_hex_vocabulary`).
- `g9n9n_remote/mapper.py`: `KeyMapper` HID-to-UInput translation + modal delegation.
- `g9n9n_remote/system.py`: `CommandRunner` test seam (`SubprocessCommandRunner`) + `find_binary`.
- `g9n9n_remote/control_backend.py` & `g9n9n_remote/web_ui.py`: Control Center backend and loopback HTTP UI (`127.0.0.1:8765`).
- `g9n9n_remote/palette_osd.py` & `g9n9n_remote/tray.py`: GTK3 floating OSD (`WindowTypeHint.NOTIFICATION`) + GNOME tray launcher.

## Hardware, Wayland & External CLI Facts
- **G9N9N `0x0110` HID keycodes**: YouTube/Netflix emit `588` (`KEY_CAMERA_ACCESS_DISABLE`) / `589` (`KEY_CAMERA_ACCESS_TOGGLE`), not `KEY_MACRO1`/`KEY_MACRO2`.
- **G9N9N `0x0110` Voice button**: Sends BLE ATVV (`atvvoice.service` journal), not HID `KEY_SEARCH`.
- **Wayland `wl-copy`**: Forks a background clipboard holder; `SubprocessCommandRunner` must detach stdio (`DEVNULL`) to avoid 5s timeouts.
- **Wayland OSD focus**: `WindowTypeHint.NOTIFICATION` keeps terminal focus intact; never rely on stealing Wayland focus for `Hex` input—use `hex dictation stop --print`.
- **Hex CLI flags**: `hex vocabulary add --sounds-like "a,b" <term>`; `hex dictation stop --print` exits `4` when no speech was heard.
- **Skill Discovery**: `~/.claude/skills` and `~/.gemini/config/skills` use directory symlinks; always walk with `followlinks=True`.
