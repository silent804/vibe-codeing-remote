"""Quick Command Palette state machine for remote and Web UI control."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import threading
from typing import Any

from g9n9n_remote.config import AppConfig, CommandMacro
from g9n9n_remote.macro_runner import CommandMacroRunner, record_recent_macro
from g9n9n_remote.skill_discovery import (
    DiscoveredCommand,
    discover_commands,
    filter_commands,
)

PALETTE_TABS: tuple[str, ...] = ("pinned", "recent", "all")


def _macro_to_discovered(macro: CommandMacro) -> DiscoveredCommand:
    return DiscoveredCommand(
        id=macro.id,
        label=macro.label,
        command=macro.command,
        prefix=macro.prefix,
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


def _serialize_item(cmd: DiscoveredCommand, *, pinned: bool) -> dict[str, Any]:
    return {
        "id": cmd.id,
        "label": cmd.label,
        "command": cmd.command,
        "prefix": cmd.prefix,
        "source": cmd.source,
        "description": cmd.description,
        "aliases": list(cmd.aliases),
        "auto_enter": cmd.auto_enter,
        "pinned": pinned,
    }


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

        self._is_open = False
        self._active_tab = "pinned"
        self._selected_index = 0
        self._query = ""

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
            snap = self._snapshot_locked()
        self._notify_state_change(snap)

    def close(self) -> None:
        """Close the palette without executing any command."""
        with self._lock:
            self._is_open = False
            self._selected_index = 0
            self._query = ""
            snap = self._snapshot_locked()
        self._notify_state_change(snap)

    def toggle(self) -> bool:
        """Toggle palette open/closed state and return the new is_open value."""
        with self._lock:
            if self._is_open:
                self._is_open = False
                self._selected_index = 0
                self._query = ""
            else:
                self._is_open = True
                self._active_tab = "pinned"
                self._selected_index = 0
                self._query = ""
            is_open = self._is_open
            snap = self._snapshot_locked()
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
            self._is_open = False
            self._selected_index = 0
            self._query = ""
            runner = self._macro_runner
            on_execute = self._on_execute
            on_mru_update = self._on_mru_update
            config = self._config
            snap = self._snapshot_locked()

        if runner is not None:
            runner.execute(target_macro)
            if runner.recent_macro_ids is not config.recent_macro_ids:
                config.recent_macro_ids[:] = list(runner.recent_macro_ids)
        else:
            if on_execute is not None:
                on_execute(target_macro)
            record_recent_macro(config.recent_macro_ids, target_macro.id)

        if on_mru_update is not None:
            on_mru_update(list(config.recent_macro_ids))

        self._notify_state_change(snap)
        return target_macro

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

        for macro in self._config.macros:
            cmd = _macro_to_discovered(macro)
            entry = (cmd, macro)
            by_id[macro.id] = entry
            ordered.append(entry)

        for cmd in self._discovered:
            if cmd.id not in by_id:
                entry = (cmd, None)
                by_id[cmd.id] = entry
                ordered.append(entry)

        return by_id, ordered

    def _items_for_tab_locked(
        self,
        tab: str,
    ) -> list[tuple[DiscoveredCommand, CommandMacro | None]]:
        by_id, ordered = self._catalog_locked()
        if tab == "pinned":
            return [
                (_macro_to_discovered(macro), macro)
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
            _serialize_item(cmd, pinned=bool(macro.pinned) if macro is not None else False)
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
            "items": serialized,
        }

    def _notify_state_change(self, snap: dict[str, Any]) -> None:
        if self._on_state_change is not None:
            self._on_state_change(snap)
