"""Tests for the non-focus-stealing GTK3 Quick Command Palette OSD."""

from __future__ import annotations

import unittest

from g9n9n_remote.palette_osd import PaletteOsdWindow, attach_palette_osd, format_osd_content


class _FakeStyleContext:
    def __init__(self) -> None:
        self.classes: list[str] = []

    def add_class(self, name: str) -> None:
        self.classes.append(name)


class _FakeWidget:
    def __init__(self) -> None:
        self._style = _FakeStyleContext()
        self.children: list[_FakeWidget] = []

    def get_style_context(self) -> _FakeStyleContext:
        return self._style

    def get_children(self) -> list[_FakeWidget]:
        return list(self.children)

    def remove(self, child: _FakeWidget) -> None:
        self.children.remove(child)


class _FakeWindow(_FakeWidget):
    def __init__(self, **kwargs: object) -> None:
        super().__init__()
        self.kwargs = kwargs
        self.visible = False
        self.accept_focus: bool | None = None
        self.focus_on_map: bool | None = None
        self.keep_above: bool | None = None
        self.decorated: bool | None = None
        self.type_hint: object = None

    def set_title(self, _title: str) -> None:
        pass

    def set_decorated(self, value: bool) -> None:
        self.decorated = value

    def set_keep_above(self, value: bool) -> None:
        self.keep_above = value

    def set_accept_focus(self, value: bool) -> None:
        self.accept_focus = value

    def set_focus_on_map(self, value: bool) -> None:
        self.focus_on_map = value

    def set_skip_taskbar_hint(self, _value: bool) -> None:
        pass

    def set_skip_pager_hint(self, _value: bool) -> None:
        pass

    def set_resizable(self, _value: bool) -> None:
        pass

    def set_default_size(self, _w: int, _h: int) -> None:
        pass

    def set_position(self, _pos: object) -> None:
        pass

    def set_type_hint(self, hint: object) -> None:
        self.type_hint = hint

    def get_screen(self) -> object:
        return None

    def add(self, child: _FakeWidget) -> None:
        self.children.append(child)

    def show_all(self) -> None:
        self.visible = True

    def hide(self) -> None:
        self.visible = False


class _FakeBox(_FakeWidget):
    def __init__(self, **_kwargs: object) -> None:
        super().__init__()

    def pack_start(self, child: _FakeWidget, *_args: object) -> None:
        self.children.append(child)


class _FakeLabel(_FakeWidget):
    def __init__(self, label: str = "") -> None:
        super().__init__()
        self.text = label

    def set_xalign(self, _val: float) -> None:
        pass

    def set_text(self, text: str) -> None:
        self.text = text


class _FakeGtk:
    STYLE_PROVIDER_PRIORITY_APPLICATION = 600

    class WindowType:
        TOPLEVEL = 0

    class WindowPosition:
        CENTER = 1

    class Orientation:
        VERTICAL = 1
        HORIZONTAL = 0

    Window = _FakeWindow
    Box = _FakeBox
    Label = _FakeLabel


class _FakeGdk:
    class WindowTypeHint:
        NOTIFICATION = 14
        DIALOG = 1


class _FakeGLib:
    def __init__(self) -> None:
        self.timeouts: list[tuple[int, object]] = []

    def timeout_add(self, interval: int, fn: object) -> int:
        self.timeouts.append((interval, fn))
        return 1


class _FakeBackend:
    def __init__(self, snap: dict[str, object]) -> None:
        self.snap = snap

    def get_palette(self) -> dict[str, object]:
        return self.snap


class TestPaletteOsd(unittest.TestCase):
    def test_format_osd_content_highlights_active_tab_and_selected_row(self) -> None:
        header, rows = format_osd_content(
            {
                "is_open": True,
                "active_tab": "pinned",
                "tabs": ["pinned", "recent", "all"],
                "selected_index": 1,
                "query": "",
                "items": [
                    {"id": "usage", "label": "Usage", "command": "usage", "prefix": "/"},
                    {"id": "compact", "label": "Compact", "command": "compact", "prefix": "/"},
                ],
            }
        )
        self.assertIn("[PINNED]", header)
        self.assertEqual(len(rows), 2)
        self.assertFalse(rows[0][0])
        self.assertTrue(rows[1][0])
        self.assertTrue(rows[1][1].startswith("▶ /compact"))

    def test_osd_window_never_steals_focus_and_toggles_visibility(self) -> None:
        osd = PaletteOsdWindow(_FakeGtk, _FakeGdk)
        self.assertFalse(osd.window.accept_focus)
        self.assertFalse(osd.window.focus_on_map)
        self.assertTrue(osd.window.keep_above)
        self.assertFalse(osd.window.decorated)

        osd.sync({"is_open": True, "active_tab": "pinned", "selected_index": 0, "items": []})
        self.assertTrue(osd.window.visible)

        osd.sync({"is_open": False, "active_tab": "pinned", "selected_index": 0, "items": []})
        self.assertFalse(osd.window.visible)

    def test_attach_palette_osd_registers_fast_poll_timer(self) -> None:
        glib = _FakeGLib()
        backend = _FakeBackend({"is_open": True, "active_tab": "pinned", "selected_index": 0, "items": []})
        osd = attach_palette_osd(_FakeGtk, _FakeGdk, glib, backend, poll_ms=100)
        self.assertTrue(osd.window.visible)
        self.assertEqual(len(glib.timeouts), 1)
        self.assertEqual(glib.timeouts[0][0], 100)

    def test_osd_escape_key_triggers_on_close(self) -> None:
        closed: list[bool] = []
        osd = PaletteOsdWindow(_FakeGtk, _FakeGdk, on_close=lambda: closed.append(True))

        class _EscEvent:
            keyval = 65307

        self.assertTrue(osd._handle_key_press(None, _EscEvent()))
        self.assertEqual(closed, [True])


if __name__ == "__main__":
    unittest.main()
