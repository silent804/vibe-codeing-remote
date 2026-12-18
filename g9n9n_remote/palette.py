"""Quick Command Palette state machine for remote and Web UI control."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from typing import Any

from g9n9n_remote.config import AppConfig, CommandMacro
from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import (
    KEY_BACK,
    KEY_DOWN,
    KEY_ENTER,
    KEY_LEFT,
    KEY_RIGHT,
    KEY_SELECT,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_STATE_REPEAT,
    KEY_UP,
)
from g9n9n_remote.macro_runner import CommandMacroRunner, record_recent_macro
from g9n9n_remote.skill_discovery import (
    DiscoveredCommand,
    discover_commands,
    filter_commands,
    serialize_command,
)

PALETTE_TABS: tuple[str, ...] = ("pinned", "recent", "all")
PALETTE_NAV_CODES: frozenset[int] = frozenset(
    {KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_SELECT, KEY_ENTER, KEY_BACK}
)
_PALETTE_REPEAT_DELAY = 0.45
_PALETTE_REPEAT_INTERVAL = 0.20


def _effective_prefix(source: str, item_prefix: str, global_skill_prefix: str) -> str:
    if source != "builtin" and global_skill_prefix != "auto":
        return global_skill_prefix
    return item_prefix


def _macro_to_discovered(
    macro: CommandMacro,
    global_skill_prefix: str = "auto",
) -> DiscoveredCommand:
    prefix = _effective_prefix(macro.source, macro.prefix, global_skill_prefix)
    return DiscoveredCommand(
        id=macro.id,
        label=f"{prefix}{macro.command}" if macro.label == f"{macro.prefix}{macro.command}" else macro.label,
        command=macro.command,
        prefix=prefix,
        source=macro.source,
        description="",
        aliases=tuple(macro.aliases),
        auto_enter=macro.auto_enter,
    )


def _discovered_to_macro(cmd: DiscoveredCommand, *, pinned: bool = False) -> CommandMacro:
    return CommandMacro(
        id=cmd.id,
        label=cmd.label,
        command=cmd.command,
        prefix=cmd.prefix,
        auto_enter=cmd.auto_enter,
        pinned=pinned,
        aliases=list(cmd.aliases),
        source=cmd.source,
    )


class PaletteController:
    """Thread-safe state machine for the 3-tab Quick Command Palette."""

    def __init__(
        self,
        config: AppConfig,
        *,
        macro_runner: CommandMacroRunner | None = None,
        discovered_commands: Iterable[DiscoveredCommand] | None = None,
        on_execute: Callable[[CommandMacro], None] | None = None,
        on_mru_update: Callable[[list[str]], None] | None = None,
        on_state_change: Callable[[dict[str, Any]], None] | None = None,
        state_path: Path | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._config = config
        self._macro_runner = macro_runner
        self._discovered = (
            list(discovered_commands)
            if discovered_commands is not None
            else discover_commands()
        )
        self._on_execute = on_execute
        self._on_mru_update = on_mru_update
        self._on_state_change = on_state_change
        self._state_path = Path(state_path) if state_path is not None else None
        self._last_state_mtime_ns: int | None = None

        self._is_open = False
        self._active_tab = "pinned"
        self._selected_index = 0
        self._query = ""
        self._voice_capture = False
        self._intercepted_codes: set[int] = set()
        self._repeat_code: int | None = None
        self._repeat_started_at: float | None = None
        self._last_repeat_at: float | None = None

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._is_open

    @property
    def active_tab(self) -> str:
        with self._lock:
            return self._active_tab

    @property
    def selected_index(self) -> int:
        with self._lock:
            return self._selected_index

    @property
    def query(self) -> str:
        with self._lock:
            return self._query

    def update_config(self, config: AppConfig) -> None:
        """Replace the active AppConfig and clamp selection to valid bounds."""
        with self._lock:
            self._config = config
            self._clamp_selection_locked()
            snap = self._snapshot_locked()
        self._notify_state_change(snap)

    def refresh_discovered(
        self,
        discovered_commands: Iterable[DiscoveredCommand] | None = None,
    ) -> None:
        """Reload discovered commands and clamp selection."""
        commands = (
            list(discovered_commands)
            if discovered_commands is not None
            else discover_commands()
        )
        with self._lock:
            self._discovered = commands
            self._clamp_selection_locked()
            snap = self._snapshot_locked()
        self._notify_state_change(snap)

    def open(self) -> None:
        """Open the palette on the default 'pinned' tab."""
        with self._lock:
            self._is_open = True
            self._active_tab = "pinned"
            self._selected_index = 0
            self._query = ""
            self._voice_capture = False
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)

    def open_voice_skill(self) -> None:
        """Open the palette on 'all' tab with voice_capture enabled for Hex dictation."""
        with self._lock:
            self._is_open = True
            self._active_tab = "all"
            self._selected_index = 0
            self._query = ""
            self._voice_capture = True
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)

    def enable_voice_capture(self) -> None:
        """Switch an open palette to 'all' tab with voice_capture enabled."""
        with self._lock:
            if not self._is_open:
                return
            self._active_tab = "all"
            self._selected_index = 0
            self._query = ""
            self._voice_capture = True
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)

    def close(self) -> None:
        """Close the palette without executing any command."""
        with self._lock:
            self._is_open = False
            self._selected_index = 0
            self._query = ""
            self._voice_capture = False
            self._clear_repeat_locked()
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)

    def on_voice_started(self) -> bool:
        """Enable voice_capture on the 'all' tab if the palette is currently open."""
        with self._lock:
            if not self._is_open:
                return False
            self._active_tab = "all"
            self._selected_index = 0
            self._query = ""
            self._voice_capture = True
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)
        return True

    def handle_event(self, event: KeyEvent) -> bool:
        """Intercept navigation/selection events while open (and trailing releases after close)."""
        with self._lock:
            open_now = self._is_open
            intercepted = event.code in self._intercepted_codes

        if not open_now:
            if intercepted:
                if event.value == KEY_STATE_RELEASE:
                    with self._lock:
                        self._intercepted_codes.discard(event.code)
                    return True
                if event.value == KEY_STATE_REPEAT:
                    return True
            return False

        if event.code not in PALETTE_NAV_CODES:
            return False

        if event.value == KEY_STATE_RELEASE:
            with self._lock:
                self._intercepted_codes.discard(event.code)
                if event.code == self._repeat_code:
                    self._clear_repeat_locked()
            return True

        if event.value == KEY_STATE_REPEAT:
            if event.code == KEY_UP:
                self.move_up()
            elif event.code == KEY_DOWN:
                self.move_down()
            return True

        if event.value != KEY_STATE_PRESS:
            return True

        with self._lock:
            self._intercepted_codes.add(event.code)
            if event.code in (KEY_UP, KEY_DOWN):
                self._repeat_code = event.code
                self._repeat_started_at = event.timestamp
                self._last_repeat_at = event.timestamp

        if event.code == KEY_UP:
            self.move_up()
        elif event.code == KEY_DOWN:
            self.move_down()
        elif event.code == KEY_LEFT:
            self.prev_tab()
        elif event.code == KEY_RIGHT:
            self.next_tab()
        elif event.code in (KEY_SELECT, KEY_ENTER):
            self.confirm()
        elif event.code == KEY_BACK:
            self.close()
        return True

    def tick(self, now: float) -> None:
        """Sync disk state and advance hold-to-scroll repeat while open."""
        self.sync_from_disk()
        repeat_action: str | None = None
        with self._lock:
            if not self._is_open:
                self._clear_repeat_locked()
            elif (
                self._repeat_code in (KEY_UP, KEY_DOWN)
                and self._repeat_started_at is not None
                and self._last_repeat_at is not None
                and (now - self._repeat_started_at) >= _PALETTE_REPEAT_DELAY
                and (now - self._last_repeat_at) >= _PALETTE_REPEAT_INTERVAL
            ):
                repeat_action = "up" if self._repeat_code == KEY_UP else "down"
                self._last_repeat_at = now
        if repeat_action == "up":
            self.move_up()
        elif repeat_action == "down":
            self.move_down()

    def _clear_repeat_locked(self) -> None:
        self._repeat_code = None
        self._repeat_started_at = None
        self._last_repeat_at = None

    def toggle(self) -> bool:
        """Toggle palette open/closed state and return the new is_open value."""
        with self._lock:
            if self._is_open:
                self._is_open = False
                self._selected_index = 0
                self._query = ""
                self._voice_capture = False
            else:
                self._is_open = True
                self._active_tab = "pinned"
                self._selected_index = 0
                self._query = ""
                self._voice_capture = False
            is_open = self._is_open
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)
        return is_open

    def next_tab(self) -> str:
        """Cycle forward through pinned -> recent -> all."""
        with self._lock:
            idx = PALETTE_TABS.index(self._active_tab)
            self._active_tab = PALETTE_TABS[(idx + 1) % len(PALETTE_TABS)]
            self._selected_index = 0
            active = self._active_tab
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)
        return active

    def prev_tab(self) -> str:
        """Cycle backward through pinned -> all -> recent."""
        with self._lock:
            idx = PALETTE_TABS.index(self._active_tab)
            self._active_tab = PALETTE_TABS[(idx - 1) % len(PALETTE_TABS)]
            self._selected_index = 0
            active = self._active_tab
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)
        return active

    def set_tab(self, tab: str) -> str:
        """Switch directly to a specific palette tab ('pinned', 'recent', or 'all')."""
        if tab not in PALETTE_TABS:
            allowed = ", ".join(PALETTE_TABS)
            raise ValueError(f"Unsupported palette tab {tab!r}; expected one of: {allowed}")
        with self._lock:
            self._active_tab = tab
            self._selected_index = 0
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)
        return tab

    def move_up(self) -> int:
        """Move selection cursor up, wrapping around non-empty lists."""
        with self._lock:
            items = self._items_for_tab_locked(self._active_tab)
            if not items:
                self._selected_index = 0
            else:
                self._selected_index = (self._selected_index - 1) % len(items)
            selected = self._selected_index
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)
        return selected

    def move_down(self) -> int:
        """Move selection cursor down, wrapping around non-empty lists."""
        with self._lock:
            items = self._items_for_tab_locked(self._active_tab)
            if not items:
                self._selected_index = 0
            else:
                self._selected_index = (self._selected_index + 1) % len(items)
            selected = self._selected_index
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)
        return selected

    def set_query(self, query: str) -> None:
        """Set fuzzy filter query (used by the 'all' tab) and reset cursor to valid range."""
        if not isinstance(query, str):
            raise TypeError(f"query must be a str, got {type(query).__name__}")
        with self._lock:
            self._query = query
            self._selected_index = 0
            self._clamp_selection_locked()
            snap = self._snapshot_locked()
            self._write_state_locked(snap)
        self._notify_state_change(snap)

    def confirm(self) -> CommandMacro | None:
        """Execute the currently selected item, update MRU, and close the palette."""
        with self._lock:
            items = self._items_for_tab_locked(self._active_tab)
            if not items:
                return None
            idx = min(max(self._selected_index, 0), len(items) - 1)
            selected_cmd, macro = items[idx]
            target_macro = macro if macro is not None else _discovered_to_macro(selected_cmd)
            skill_prefix = self._config.skill_prefix
            self._is_open = False
            self._selected_index = 0
            self._query = ""
            self._voice_capture = False
            self._clear_repeat_locked()
            runner = self._macro_runner
            on_execute = self._on_execute
            on_mru_update = self._on_mru_update
            snap = self._snapshot_locked()
            self._write_state_locked(snap)

        executed_ok = False
        if runner is not None:
            try:
                runner.execute(target_macro, global_skill_prefix=skill_prefix)
                executed_ok = True
            except Exception as exc:
                print(f"Palette macro execution failed: {exc}", file=sys.stderr)
        elif on_execute is not None:
            try:
                effective_macro = CommandMacro(
                    id=target_macro.id,
                    label=target_macro.label,
                    command=target_macro.command,
                    prefix=_effective_prefix(target_macro.source, target_macro.prefix, skill_prefix),
                    auto_enter=target_macro.auto_enter,
                    pinned=target_macro.pinned,
                    aliases=list(target_macro.aliases),
                    source=target_macro.source,
                )
                on_execute(effective_macro)
                executed_ok = True
            except Exception as exc:
                print(f"Palette macro execution failed: {exc}", file=sys.stderr)
        else:
            executed_ok = True

        recent_snapshot: list[str] | None = None
        if executed_ok:
            with self._lock:
                if runner is not None and runner.recent_macro_ids is not self._config.recent_macro_ids:
                    self._config.recent_macro_ids[:] = list(runner.recent_macro_ids)
                elif runner is None:
                    record_recent_macro(self._config.recent_macro_ids, target_macro.id)
                if on_mru_update is not None:
                    recent_snapshot = list(self._config.recent_macro_ids)

            if on_mru_update is not None and recent_snapshot is not None:
                on_mru_update(recent_snapshot)

        self._notify_state_change(snap)
        return target_macro

    def sync_from_disk(self) -> bool:
        """Reload palette state from state_path if modified since last seen."""
        if self._state_path is None:
            return False
        with self._lock:
            try:
                mtime_ns = self._state_path.stat().st_mtime_ns
            except OSError:
                return False
            if self._last_state_mtime_ns is not None and mtime_ns <= self._last_state_mtime_ns:
                return False
            try:
                data = json.loads(self._state_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return False
            if not isinstance(data, dict):
                return False

            is_open = data.get("is_open")
            active_tab = data.get("active_tab")
            selected_index = data.get("selected_index")
            query = data.get("query")
            voice_capture = data.get("voice_capture")
            if isinstance(is_open, bool):
                self._is_open = is_open
            if isinstance(active_tab, str) and active_tab in PALETTE_TABS:
                self._active_tab = active_tab
            if isinstance(selected_index, int) and not isinstance(selected_index, bool):
                self._selected_index = selected_index
            if isinstance(query, str):
                self._query = query
            if isinstance(voice_capture, bool):
                self._voice_capture = voice_capture
            self._clamp_selection_locked()
            self._last_state_mtime_ns = mtime_ns
            return True

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of palette state and active tab items."""
        with self._lock:
            return self._snapshot_locked()

    def _clamp_selection_locked(self) -> None:
        items = self._items_for_tab_locked(self._active_tab)
        if not items:
            self._selected_index = 0
        elif self._selected_index >= len(items) or self._selected_index < 0:
            self._selected_index = 0

    def _catalog_locked(
        self,
    ) -> tuple[
        dict[str, tuple[DiscoveredCommand, CommandMacro | None]],
        list[tuple[DiscoveredCommand, CommandMacro | None]],
    ]:
        by_id: dict[str, tuple[DiscoveredCommand, CommandMacro | None]] = {}
        ordered: list[tuple[DiscoveredCommand, CommandMacro | None]] = []
        seen_keys: set[tuple[str, str]] = set()

        global_prefix = self._config.skill_prefix
        for macro in self._config.macros:
            cmd = _macro_to_discovered(macro, global_prefix)
            entry = (cmd, macro)
            by_id[macro.id] = entry
            key = (cmd.prefix, cmd.command.lower())
            if key not in seen_keys:
                seen_keys.add(key)
                ordered.append(entry)

        for cmd in self._discovered:
            eff_prefix = _effective_prefix(cmd.source, cmd.prefix, global_prefix)
            eff_cmd = (
                cmd
                if eff_prefix == cmd.prefix
                else DiscoveredCommand(
                    id=cmd.id,
                    label=f"{eff_prefix}{cmd.command}",
                    command=cmd.command,
                    prefix=eff_prefix,
                    source=cmd.source,
                    description=cmd.description,
                    aliases=cmd.aliases,
                    auto_enter=cmd.auto_enter,
                )
            )
            entry = (eff_cmd, None)
            if cmd.id not in by_id:
                by_id[cmd.id] = entry
            key = (eff_cmd.prefix, eff_cmd.command.lower())
            if key not in seen_keys:
                seen_keys.add(key)
                ordered.append(entry)

        return by_id, ordered

    def _items_for_tab_locked(
        self,
        tab: str,
    ) -> list[tuple[DiscoveredCommand, CommandMacro | None]]:
        by_id, ordered = self._catalog_locked()
        if tab == "pinned":
            return [
                (_macro_to_discovered(macro, self._config.skill_prefix), macro)
                for macro in self._config.macros
                if macro.pinned
            ]
        if tab == "recent":
            recent_items: list[tuple[DiscoveredCommand, CommandMacro | None]] = []
            for macro_id in self._config.recent_macro_ids:
                entry = by_id.get(macro_id)
                if entry is not None:
                    recent_items.append(entry)
            return recent_items
        if tab == "all":
            if not self._query.strip():
                return ordered
            filtered = filter_commands([cmd for cmd, _ in ordered], self._query)
            return [by_id[cmd.id] for cmd in filtered]
        raise ValueError(f"Unsupported palette tab {tab!r}")

    def _snapshot_locked(self) -> dict[str, Any]:
        items = self._items_for_tab_locked(self._active_tab)
        serialized = [
            serialize_command(cmd, pinned=bool(macro.pinned) if macro is not None else False)
            for cmd, macro in items
        ]
        selected_index = (
            min(max(self._selected_index, 0), len(serialized) - 1) if serialized else 0
        )
        return {
            "is_open": self._is_open,
            "active_tab": self._active_tab,
            "tabs": list(PALETTE_TABS),
            "selected_index": selected_index,
            "query": self._query,
            "voice_capture": self._voice_capture,
            "items": serialized,
        }

    def _write_state_locked(self, snap: dict[str, Any]) -> None:
        if self._state_path is None:
            return
        tmp_path: str | None = None
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._state_path.parent,
                prefix=f".{self._state_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = tmp_file.name
                json.dump(snap, tmp_file, indent=2)
                tmp_file.write("\n")
                tmp_file.flush()
            os.replace(tmp_path, self._state_path)
            tmp_path = None
            self._last_state_mtime_ns = self._state_path.stat().st_mtime_ns
        except OSError:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def _notify_state_change(self, snap: dict[str, Any]) -> None:
        if self._on_state_change is not None:
            self._on_state_change(snap)
