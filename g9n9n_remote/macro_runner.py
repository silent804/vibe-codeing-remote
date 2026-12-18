"""Wayland clipboard + Ctrl+Shift+V command macro delivery and MRU tracking."""

from __future__ import annotations

from collections.abc import Callable
import threading

from g9n9n_remote.config import CommandMacro
from g9n9n_remote.events import VirtualKeyboardSink
from g9n9n_remote.keycodes import (
    KEY_ENTER,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_V,
)
from g9n9n_remote.system import CommandRunner

MAX_RECENT_MACROS = 15


def resolve_macro_prefix(
    macro: CommandMacro,
    global_skill_prefix: str = "auto",
) -> str:
    """Return the effective prefix for a macro given the global skill_prefix setting."""
    if macro.source != "builtin" and global_skill_prefix != "auto":
        return global_skill_prefix
    return macro.prefix


def format_macro_text(
    macro: CommandMacro,
    *,
    global_skill_prefix: str = "auto",
) -> str:
    """Assemble macro prefix and command without duplicating an existing prefix."""
    prefix = resolve_macro_prefix(macro, global_skill_prefix)
    if prefix and not macro.command.startswith(prefix):
        return f"{prefix}{macro.command}"
    return macro.command


def record_recent_macro(
    recent_macro_ids: list[str],
    macro_id: str,
    *,
    max_items: int = MAX_RECENT_MACROS,
) -> list[str]:
    """Move macro_id to the front of recent_macro_ids in-place and cap length."""
    updated = [macro_id] + [existing for existing in recent_macro_ids if existing != macro_id]
    recent_macro_ids[:] = updated[:max_items]
    return recent_macro_ids


class CommandMacroRunner:
    """Deliver CommandMacro text to the focused Wayland terminal via wl-copy + Ctrl+Shift+V."""

    def __init__(
        self,
        runner: CommandRunner,
        sink: VirtualKeyboardSink,
        recent_macro_ids: list[str] | None = None,
        *,
        max_recent: int = MAX_RECENT_MACROS,
        on_mru_update: Callable[[list[str]], None] | None = None,
    ) -> None:
        self._runner = runner
        self._sink = sink
        self.recent_macro_ids = recent_macro_ids if recent_macro_ids is not None else []
        self._max_recent = max_recent
        self._on_mru_update = on_mru_update
        self._lock = threading.Lock()

    def execute(
        self,
        macro: CommandMacro,
        *,
        global_skill_prefix: str = "auto",
    ) -> None:
        """Copy the formatted macro command to Wayland clipboard, paste it, and update MRU."""
        with self._lock:
            text = format_macro_text(macro, global_skill_prefix=global_skill_prefix)
            result = self._runner.run(["wl-copy", "--", text])
            if not result.ok:
                detail = result.stderr.strip() or f"exit status {result.returncode}"
                raise RuntimeError(f"wl-copy failed: {detail}")

            self._emit_paste()
            if macro.auto_enter:
                self._emit_enter()

            record_recent_macro(
                self.recent_macro_ids,
                macro.id,
                max_items=self._max_recent,
            )
            if self._on_mru_update is not None:
                self._on_mru_update(list(self.recent_macro_ids))

    def _emit_paste(self) -> None:
        self._sink.write_key(KEY_LEFTCTRL, KEY_STATE_PRESS)
        self._sink.write_key(KEY_LEFTSHIFT, KEY_STATE_PRESS)
        self._sink.write_key(KEY_V, KEY_STATE_PRESS)
        self._sink.syn()
        self._sink.write_key(KEY_V, KEY_STATE_RELEASE)
        self._sink.write_key(KEY_LEFTSHIFT, KEY_STATE_RELEASE)
        self._sink.write_key(KEY_LEFTCTRL, KEY_STATE_RELEASE)
        self._sink.syn()

    def _emit_enter(self) -> None:
        self._sink.write_key(KEY_ENTER, KEY_STATE_PRESS)
        self._sink.syn()
        self._sink.write_key(KEY_ENTER, KEY_STATE_RELEASE)
        self._sink.syn()
