"""Non-focus-stealing GTK3 floating OSD window for Quick Command Palette."""

from __future__ import annotations

from typing import Any

_OSD_CSS = b"""
window.g9n9n-palette-osd {
    background-color: rgba(18, 22, 30, 0.94);
    border: 1px solid rgba(99, 179, 237, 0.55);
    border-radius: 12px;
}
.g9n9n-osd-box {
    padding: 14px 18px;
}
.g9n9n-osd-title {
    color: #90cdf4;
    font-weight: bold;
    font-size: 13px;
    margin-bottom: 6px;
}
.g9n9n-osd-tabs {
    color: #cbd5e0;
    font-family: monospace;
    font-size: 12px;
    margin-bottom: 8px;
}
.g9n9n-osd-row {
    color: #e2e8f0;
    font-family: monospace;
    font-size: 14px;
    padding: 4px 8px;
    border-radius: 6px;
}
.g9n9n-osd-row-selected {
    background-color: #2b6cb0;
    color: #ffffff;
    font-weight: bold;
}
.g9n9n-osd-hint {
    color: #a0aec0;
    font-size: 11px;
    margin-top: 8px;
}
"""


def format_osd_content(
    snapshot: dict[str, Any],
    *,
    max_items: int = 8,
) -> tuple[str, list[tuple[bool, str]]]:
    """Format tab header and visible item rows from a PaletteController snapshot."""
    tabs = snapshot.get("tabs") or ["pinned", "recent", "all"]
    active_tab = str(snapshot.get("active_tab", "pinned"))
    tab_parts: list[str] = []
    for tab in tabs:
        name = str(tab).upper()
        tab_parts.append(f"[{name}]" if str(tab) == active_tab else f" {name} ")
    header = "  ".join(tab_parts)
    query = str(snapshot.get("query") or "").strip()
    if query:
        header = f"{header}   filter: {query}"

    items = snapshot.get("items") or []
    if not isinstance(items, list) or not items:
        return header, [(False, "(empty)")]

    selected_idx = int(snapshot.get("selected_index", 0) or 0)
    selected_idx = max(0, min(selected_idx, len(items) - 1))
    half = max_items // 2
    start = max(0, selected_idx - half)
    end = start + max_items
    if end > len(items):
        end = len(items)
        start = max(0, end - max_items)

    rows: list[tuple[bool, str]] = []
    for idx in range(start, end):
        item = items[idx]
        if not isinstance(item, dict):
            continue
        prefix = str(item.get("prefix", ""))
        command = str(item.get("command", ""))
        source = str(item.get("source", ""))
        cmd_text = f"{prefix}{command}"
        text = f"{cmd_text}  [{source}]" if source else cmd_text
        is_sel = idx == selected_idx
        rows.append((is_sel, f"{'▶ ' if is_sel else '  '}{text}"))
    return header, rows


class PaletteOsdWindow:
    """Floating always-on-top GTK3 OSD that mirrors Quick Command Palette state."""

    def __init__(
        self,
        gtk_mod: Any,
        gdk_mod: Any,
        *,
        on_query_change: Any = None,
        on_close: Any = None,
    ) -> None:
        self._gtk = gtk_mod
        self._gdk = gdk_mod
        self._on_query_change = on_query_change
        self._on_close = on_close
        self._last_state_key: tuple[Any, ...] | None = None
        self._last_voice_capture = False
        self._suppress_entry_signal = False

        win = gtk_mod.Window(type=gtk_mod.WindowType.TOPLEVEL)
        win.set_title("G9N9N Quick Command Palette")
        win.set_decorated(False)
        win.set_keep_above(True)
        win.set_accept_focus(False)
        win.set_focus_on_map(False)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        win.set_resizable(False)
        win.set_default_size(420, -1)
        win.set_position(gtk_mod.WindowPosition.CENTER)
        win.set_type_hint(gdk_mod.WindowTypeHint.NOTIFICATION)

        style_ctx = win.get_style_context()
        style_ctx.add_class("g9n9n-palette-osd")
        self._install_css(win)

        if hasattr(win, "connect"):
            win.connect("key-press-event", self._handle_key_press)

        container = gtk_mod.Box(orientation=gtk_mod.Orientation.VERTICAL, spacing=2)
        container.get_style_context().add_class("g9n9n-osd-box")

        title_row = gtk_mod.Box(orientation=gtk_mod.Orientation.HORIZONTAL, spacing=6)
        title = gtk_mod.Label(label="Quick Command Palette")
        title.set_xalign(0.0)
        title.get_style_context().add_class("g9n9n-osd-title")
        title_row.pack_start(title, True, True, 0)
        if hasattr(gtk_mod, "Button"):
            close_btn = gtk_mod.Button(label="✕")
            if hasattr(close_btn, "set_can_focus"):
                close_btn.set_can_focus(False)
            if hasattr(close_btn, "connect"):
                close_btn.connect("clicked", lambda *_args: self._trigger_close())
            title_row.pack_start(close_btn, False, False, 0)
        container.pack_start(title_row, False, False, 0)

        self._tabs_label = gtk_mod.Label(label="")
        self._tabs_label.set_xalign(0.0)
        self._tabs_label.get_style_context().add_class("g9n9n-osd-tabs")
        container.pack_start(self._tabs_label, False, False, 0)

        self._entry: Any = None
        if hasattr(gtk_mod, "Entry"):
            entry = gtk_mod.Entry()
            if hasattr(entry, "set_placeholder_text"):
                entry.set_placeholder_text("Speak skill name...")
            if hasattr(entry, "connect"):
                entry.connect("changed", self._handle_entry_changed)
            container.pack_start(entry, False, False, 4)
            self._entry = entry

        self._rows_box = gtk_mod.Box(orientation=gtk_mod.Orientation.VERTICAL, spacing=2)
        container.pack_start(self._rows_box, False, False, 0)

        hint = gtk_mod.Label(label="↑/↓ select   ←/→ tab   OK run   Back close")
        hint.set_xalign(0.0)
        hint.get_style_context().add_class("g9n9n-osd-hint")
        container.pack_start(hint, False, False, 0)

        win.add(container)
        self.window = win

    def _install_css(self, win: Any) -> None:
        try:
            provider = self._gtk.CssProvider()
            provider.load_from_data(_OSD_CSS)
            screen = win.get_screen()
            if screen is not None:
                self._gtk.StyleContext.add_provider_for_screen(
                    screen,
                    provider,
                    self._gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
                )
        except Exception:
            pass

    def _trigger_close(self) -> None:
        if self._on_close is not None:
            self._on_close()

    def _handle_key_press(self, _widget: Any, event: Any) -> bool:
        esc_keyval = getattr(self._gdk, "KEY_Escape", 65307)
        if getattr(event, "keyval", None) == esc_keyval:
            self._trigger_close()
            return True
        return False

    def _handle_entry_changed(self, entry: Any) -> None:
        if self._suppress_entry_signal or self._on_query_change is None:
            return
        self._on_query_change(entry.get_text())

    def sync(self, snapshot: dict[str, Any]) -> None:
        """Show, update, or hide the floating OSD based on a palette snapshot."""
        is_open = bool(snapshot.get("is_open"))
        voice_capture = bool(snapshot.get("voice_capture"))
        items = snapshot.get("items") or []
        item_ids = tuple(
            str(item.get("id", "")) for item in items if isinstance(item, dict)
        )
        state_key = (
            is_open,
            voice_capture,
            snapshot.get("active_tab"),
            snapshot.get("selected_index"),
            snapshot.get("query"),
            item_ids,
        )
        if state_key == self._last_state_key:
            return
        self._last_state_key = state_key

        if not is_open:
            self._last_voice_capture = False
            self.window.set_accept_focus(False)
            self.window.set_focus_on_map(False)
            self.window.set_type_hint(self._gdk.WindowTypeHint.NOTIFICATION)
            if self._entry is not None:
                self._suppress_entry_signal = True
                self._entry.set_text("")
                self._suppress_entry_signal = False
                self._entry.hide()
            self.window.hide()
            return

        # Keep NOTIFICATION non-focus-stealing so the terminal never loses focus;
        # Hex transcripts arrive via `hex dictation stop --print` into palette.set_query().
        self._last_voice_capture = voice_capture
        self.window.set_accept_focus(False)
        self.window.set_focus_on_map(False)
        if self._entry is not None:
            self._entry.hide()

        header, rows = format_osd_content(snapshot)
        self._tabs_label.set_text(header)
        for child in list(self._rows_box.get_children()):
            self._rows_box.remove(child)
        for is_sel, text in rows:
            lbl = self._gtk.Label(label=text)
            lbl.set_xalign(0.0)
            ctx = lbl.get_style_context()
            ctx.add_class("g9n9n-osd-row")
            if is_sel:
                ctx.add_class("g9n9n-osd-row-selected")
            self._rows_box.pack_start(lbl, False, False, 0)
        self.window.show_all()
        if self._entry is not None:
            self._entry.hide()


def load_gtk_osd_toolkit() -> tuple[Any, Any, Any] | None:
    """Import Gtk, Gdk, and GLib for the floating OSD (without requiring AppIndicator3)."""
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, GLib, Gtk

        return Gtk, Gdk, GLib
    except (ImportError, ValueError, AttributeError):
        return None


def attach_palette_osd(
    gtk_mod: Any,
    gdk_mod: Any,
    glib_mod: Any,
    backend: Any,
    *,
    poll_ms: int = 120,
) -> PaletteOsdWindow:
    """Create a PaletteOsdWindow and poll backend.get_palette() on the GLib main loop."""

    def _on_query_change(query: str) -> None:
        try:
            snap = backend.palette_action("set_query", query=query)
            osd.sync(snap)
        except Exception:
            pass

    def _on_close() -> None:
        try:
            snap = backend.palette_action("close")
            osd.sync(snap)
        except Exception:
            pass

    osd = PaletteOsdWindow(
        gtk_mod,
        gdk_mod,
        on_query_change=_on_query_change,
        on_close=_on_close,
    )

    def _poll() -> bool:
        try:
            snap = backend.get_palette()
            osd.sync(snap)
        except Exception:
            pass
        return True

    _poll()
    glib_mod.timeout_add(poll_ms, _poll)
    return osd
