import sys
import types
import unittest
from unittest.mock import patch

from g9n9n_remote.discovery import InputDeviceInfo
from g9n9n_remote.evdev_adapter import (
    EvdevInputSource,
    EvdevUInputSink,
    list_evdev_devices,
)
from g9n9n_remote.events import KeyEvent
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
    KEY_STATE_PRESS,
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
        captured: dict[str, object] = {}

        class _CapturingFakeUInput(_FakeUInput):
            def __init__(self, events=None, name: str = "") -> None:
                super().__init__(events=events, name=name)
                captured["events"] = events
                captured["name"] = name

        fake_evdev = types.SimpleNamespace(UInput=_CapturingFakeUInput)
        with patch.dict(sys.modules, {"evdev": fake_evdev}):
            EvdevUInputSink(name="Test Remote")

        self.assertEqual(captured.get("name"), "Test Remote")
        events = captured.get("events")
        self.assertIsInstance(events, dict)
        assert isinstance(events, dict)
        self.assertIn(EV_KEY, events)
        capabilities = set(events[EV_KEY])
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


class TestListEvdevDevices(unittest.TestCase):
    def test_list_evdev_devices_skips_permission_error_and_returns_g9n9n(self) -> None:
        class _FakeInputDevice:
            def __init__(self, path: str) -> None:
                if path == "/dev/input/event0":
                    raise PermissionError("Permission denied")
                self.name = "G9N9N"
                self.info = types.SimpleNamespace(vendor=0x18D1, product=0x9450)
                self.closed = False

            def close(self) -> None:
                self.closed = True

        fake_evdev = types.SimpleNamespace(
            list_devices=lambda: ["/dev/input/event0", "/dev/input/event5"],
            InputDevice=_FakeInputDevice,
        )
        with patch.dict(sys.modules, {"evdev": fake_evdev}):
            devices = list_evdev_devices()

        self.assertEqual(
            devices,
            [
                InputDeviceInfo(
                    path="/dev/input/event5",
                    name="G9N9N",
                    vendor=0x18D1,
                    product=0x9450,
                )
            ],
        )


class TestEvdevInputSource(unittest.TestCase):
    def test_read_events_yields_none_on_timeout_and_key_events_when_readable(self) -> None:
        raw_event = types.SimpleNamespace(
            type=EV_KEY,
            code=KEY_UP,
            value=KEY_STATE_PRESS,
            timestamp=lambda: 12.5,
        )

        class _FakeInputDevice:
            def __init__(self, path: str) -> None:
                self.fd = 42
                self._reads = [
                    BlockingIOError("Resource temporarily unavailable"),
                    [raw_event],
                ]

            def read(self):
                item = self._reads.pop(0)
                if isinstance(item, BaseException):
                    raise item
                return item

            def close(self) -> None:
                pass

        fake_evdev = types.SimpleNamespace(InputDevice=_FakeInputDevice)
        select_results = [
            ([], [], []),
            ([42], [], []),
            ([42], [], []),
        ]

        with (
            patch.dict(sys.modules, {"evdev": fake_evdev}),
            patch(
                "g9n9n_remote.evdev_adapter.select.select",
                side_effect=select_results,
            ) as mock_select,
        ):
            source = EvdevInputSource("/dev/input/event5")
            iterator = iter(source.read_events())
            self.assertIsNone(next(iterator))
            self.assertEqual(
                next(iterator),
                KeyEvent(code=KEY_UP, value=KEY_STATE_PRESS, timestamp=12.5),
            )

        mock_select.assert_any_call([42], [], [], 0.05)


if __name__ == "__main__":
    unittest.main()
