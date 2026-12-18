import sys
import types
import unittest
from unittest.mock import patch

from g9n9n_remote.evdev_adapter import EvdevUInputSink
from g9n9n_remote.keycodes import (
    EMITTED_KEYCODES,
    EV_KEY,
    KEY_C,
    KEY_DOWN,
    KEY_ENTER,
    KEY_ESC,
    KEY_LEFT,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_PAGEDOWN,
    KEY_PAGEUP,
    KEY_RIGHT,
    KEY_SPACE,
    KEY_TAB,
    KEY_U,
    KEY_UP,
)


class _FakeUInput:
    def __init__(self, events=None, name: str = "") -> None:
        self.events = events
        self.name = name
        self.writes: list[tuple[int, int, int]] = []
        self.syn_calls = 0
        self.closed = False

    def write(self, ev_type: int, code: int, value: int) -> None:
        self.writes.append((ev_type, code, value))

    def syn(self) -> None:
        self.syn_calls += 1

    def close(self) -> None:
        self.closed = True


class TestEvdevUInputSink(unittest.TestCase):
    def test_uinput_capabilities_include_navigation_and_voice_combo_keys(self) -> None:
        fake_evdev = types.SimpleNamespace(UInput=_FakeUInput)
        with patch.dict(sys.modules, {"evdev": fake_evdev}):
            sink = EvdevUInputSink(name="Test Remote")

        ui = sink._ui
        self.assertEqual(ui.name, "Test Remote")
        self.assertIsNotNone(ui.events)
        self.assertIn(EV_KEY, ui.events)
        capabilities = set(ui.events[EV_KEY])
        for expected_key in (
            KEY_UP,
            KEY_DOWN,
            KEY_LEFT,
            KEY_RIGHT,
            KEY_ENTER,
            KEY_ESC,
            KEY_TAB,
            KEY_C,
            KEY_U,
            KEY_LEFTCTRL,
            KEY_LEFTSHIFT,
            KEY_LEFTALT,
            KEY_SPACE,
            KEY_PAGEUP,
            KEY_PAGEDOWN,
        ):
            self.assertIn(expected_key, capabilities)
        self.assertTrue(set(EMITTED_KEYCODES).issubset(capabilities))


if __name__ == "__main__":
    unittest.main()
