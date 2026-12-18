# Coding Standards

Judgement-call standards enforced during `/code-review`. Mechanical checks (`evdev` import isolation, `shell=True` ban, `innerHTML` ban, symlink traversal) are enforced deterministically by `scripts/check.py`.

1. **Zero extra PyPI dependencies in core & tests**: Keep `g9n9n_remote` and `tests/` pure Python 3 stdlib; isolate `evdev` in `evdev_adapter.py` and `gi` behind lazy imports in `tray.py` / `palette_osd.py`.
2. **Thread & lock hygiene**: Never hold a lock across external subprocess/IO callbacks (`CommandRunner.run`, `on_state_change`, `on_mru_update`, `time.sleep`). Serialize shared `UInput` emission (`CommandMacroRunner._lock`).
3. **External CLI resilience**: Never assume external Wayland/CLI tools close stdio or exit 0; handle non-zero exits without crashing `KeyMapper.handle_event()` or daemon loops.
4. **Test through high-level seams**: Inject `CommandRunner`, `VirtualKeyboardSink`, temp directories, or HTTP handlers—never depend on real `/dev/input`, Wayland display servers, or live systemd units in unit tests.
5. **Security on local HTTP**: Keep Control Center bound to `127.0.0.1` by default, validate `Origin` and `Content-Type: application/json` on `POST` routes, and build DOM nodes without `innerHTML`.
