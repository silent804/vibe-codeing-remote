import sys
import types
import unittest

from g9n9n_remote.evdev_adapter import EvdevUInputSink
from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import (
    EV_KEY,
    KEY_ASSISTANT,
    KEY_BACK,
    KEY_C,
    KEY_DOWN,
    KEY_ENTER,
    KEY_ESC,
    KEY_HOME,
    KEY_HOMEPAGE,
    KEY_LEFT,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_MACRO1,
    KEY_MACRO2,
    KEY_MEDIA,
    KEY_MUTE,
    KEY_PAGEDOWN,
    KEY_PAGEUP,
    KEY_PROG1,
    KEY_PROG2,
    KEY_RIGHT,
    KEY_SEARCH,
    KEY_SELECT,
    KEY_SPACE,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_STATE_REPEAT,
    KEY_TAB,
    KEY_U,
    KEY_UP,
    KEY_VOICECOMMAND,
    KEY_VOLUMEDOWN,
    KEY_VOLUMEUP,
    KEY_WWW,
)
from g9n9n_remote.mapper import KeyCombo, KeyMapper


class FakeUInputSink:
    def __init__(self) -> None:
        self.writes: list[tuple[int, int]] = []
        self.syn_calls: int = 0
        self.events_by_syn: list[list[tuple[int, int]]] = []
        self._pending: list[tuple[int, int]] = []
        self.closed: bool = False

    def write_key(self, code: int, value: int) -> None:
        item = (code, value)
        self.writes.append(item)
        self._pending.append(item)

    def syn(self) -> None:
        self.syn_calls += 1
        self.events_by_syn.append(list(self._pending))
        self._pending.clear()

    def close(self) -> None:
        self.closed = True


class TestKeyMapper(unittest.TestCase):
    def setUp(self) -> None:
        self.sink = FakeUInputSink()
        self.mapper = KeyMapper(self.sink)

    def test_dpad_press_repeat_release_and_syn(self) -> None:
        for key in (KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT):
            with self.subTest(key=key):
                sink = FakeUInputSink()
                mapper = KeyMapper(sink)
                mapper.handle_event(KeyEvent(code=key, value=KEY_STATE_PRESS))
                mapper.handle_event(KeyEvent(code=key, value=KEY_STATE_REPEAT))
                mapper.handle_event(KeyEvent(code=key, value=KEY_STATE_RELEASE))

                self.assertEqual(
                    sink.events_by_syn,
                    [
                        [(key, KEY_STATE_PRESS)],
                        [(key, KEY_STATE_REPEAT)],
                        [(key, KEY_STATE_RELEASE)],
                    ],
                )

    def test_ok_select_and_enter_map_to_enter(self) -> None:
        for raw_ok in (KEY_SELECT, KEY_ENTER):
            with self.subTest(raw_ok=raw_ok):
                sink = FakeUInputSink()
                mapper = KeyMapper(sink)
                mapper.handle_event(KeyEvent(code=raw_ok, value=KEY_STATE_PRESS))
                mapper.handle_event(KeyEvent(code=raw_ok, value=KEY_STATE_RELEASE))

                self.assertEqual(
                    sink.events_by_syn,
                    [
                        [(KEY_ENTER, KEY_STATE_PRESS)],
                        [(KEY_ENTER, KEY_STATE_RELEASE)],
                    ],
                )

    def test_unmapped_key_is_ignored(self) -> None:
        self.mapper.handle_event(KeyEvent(code=999, value=KEY_STATE_PRESS))
        self.mapper.handle_event(KeyEvent(code=999, value=KEY_STATE_RELEASE))
        self.assertEqual(self.sink.writes, [])
        self.assertEqual(self.sink.syn_calls, 0)

    def test_release_all_releases_only_held_keys_with_syn(self) -> None:
        self.mapper.handle_event(KeyEvent(code=KEY_UP, value=KEY_STATE_PRESS))
        self.mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS))
        self.mapper.handle_event(KeyEvent(code=KEY_UP, value=KEY_STATE_RELEASE))

        self.mapper.release_all()
        self.assertEqual(self.sink.writes[-1], (KEY_ENTER, KEY_STATE_RELEASE))
        self.assertEqual(self.sink.syn_calls, 4)

        # Calling release_all again when nothing is held should be a no-op
        self.mapper.release_all()
        self.assertEqual(self.sink.syn_calls, 4)

    def test_voice_keys_hold_and_release_ctrl_alt_space_in_order(self) -> None:
        for voice_key in (KEY_ASSISTANT, KEY_SEARCH, KEY_VOICECOMMAND):
            with self.subTest(voice_key=voice_key):
                sink = FakeUInputSink()
                mapper = KeyMapper(sink)

                mapper.handle_event(KeyEvent(code=voice_key, value=KEY_STATE_PRESS))
                mapper.handle_event(KeyEvent(code=voice_key, value=KEY_STATE_REPEAT))
                mapper.handle_event(KeyEvent(code=voice_key, value=KEY_STATE_RELEASE))

                self.assertEqual(
                    sink.events_by_syn,
                    [
                        [
                            (KEY_LEFTCTRL, KEY_STATE_PRESS),
                            (KEY_LEFTALT, KEY_STATE_PRESS),
                            (KEY_SPACE, KEY_STATE_PRESS),
                        ],
                        [(KEY_SPACE, KEY_STATE_REPEAT)],
                        [
                            (KEY_SPACE, KEY_STATE_RELEASE),
                            (KEY_LEFTALT, KEY_STATE_RELEASE),
                            (KEY_LEFTCTRL, KEY_STATE_RELEASE),
                        ],
                    ],
                )

    def test_custom_key_combo_press_and_release_order(self) -> None:
        sink = FakeUInputSink()
        mapper = KeyMapper(
            sink,
            key_map={
                KEY_SELECT: KeyCombo(
                    key=KEY_ENTER,
                    modifiers=(KEY_LEFTCTRL, KEY_LEFTALT),
                )
            },
        )

        mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS))
        mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_RELEASE))

        self.assertEqual(
            sink.events_by_syn,
            [
                [
                    (KEY_LEFTCTRL, KEY_STATE_PRESS),
                    (KEY_LEFTALT, KEY_STATE_PRESS),
                    (KEY_ENTER, KEY_STATE_PRESS),
                ],
                [
                    (KEY_ENTER, KEY_STATE_RELEASE),
                    (KEY_LEFTALT, KEY_STATE_RELEASE),
                    (KEY_LEFTCTRL, KEY_STATE_RELEASE),
                ],
            ],
        )

    def test_release_all_releases_held_combo_modifiers_and_key_in_reverse_order(self) -> None:
        self.mapper.handle_event(KeyEvent(code=KEY_ASSISTANT, value=KEY_STATE_PRESS))
        self.mapper.release_all()

        self.assertEqual(
            self.sink.events_by_syn,
            [
                [
                    (KEY_LEFTCTRL, KEY_STATE_PRESS),
                    (KEY_LEFTALT, KEY_STATE_PRESS),
                    (KEY_SPACE, KEY_STATE_PRESS),
                ],
                [
                    (KEY_SPACE, KEY_STATE_RELEASE),
                    (KEY_LEFTALT, KEY_STATE_RELEASE),
                    (KEY_LEFTCTRL, KEY_STATE_RELEASE),
                ],
            ],
        )
        # Calling release_all again should be a no-op
        self.mapper.release_all()
        self.assertEqual(self.sink.syn_calls, 2)

    def test_mute_maps_to_ctrl_c(self) -> None:
        self.mapper.handle_event(KeyEvent(code=KEY_MUTE, value=KEY_STATE_PRESS))
        self.mapper.handle_event(KeyEvent(code=KEY_MUTE, value=KEY_STATE_RELEASE))

        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_C, KEY_STATE_PRESS)],
                [(KEY_C, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
            ],
        )

    def test_home_keys_map_to_shift_tab(self) -> None:
        for raw_home in (KEY_HOMEPAGE, KEY_HOME):
            with self.subTest(raw_home=raw_home):
                sink = FakeUInputSink()
                mapper = KeyMapper(sink)
                mapper.handle_event(KeyEvent(code=raw_home, value=KEY_STATE_PRESS))
                mapper.handle_event(KeyEvent(code=raw_home, value=KEY_STATE_RELEASE))

                self.assertEqual(
                    sink.events_by_syn,
                    [
                        [(KEY_LEFTSHIFT, KEY_STATE_PRESS), (KEY_TAB, KEY_STATE_PRESS)],
                        [(KEY_TAB, KEY_STATE_RELEASE), (KEY_LEFTSHIFT, KEY_STATE_RELEASE)],
                    ],
                )

    def test_youtube_keys_map_to_alt_tab(self) -> None:
        for raw_yt in (KEY_MACRO1, KEY_WWW, KEY_PROG1):
            with self.subTest(raw_yt=raw_yt):
                sink = FakeUInputSink()
                mapper = KeyMapper(sink)
                mapper.handle_event(KeyEvent(code=raw_yt, value=KEY_STATE_PRESS))
                mapper.handle_event(KeyEvent(code=raw_yt, value=KEY_STATE_RELEASE))

                self.assertEqual(
                    sink.events_by_syn,
                    [
                        [(KEY_LEFTALT, KEY_STATE_PRESS), (KEY_TAB, KEY_STATE_PRESS)],
                        [(KEY_TAB, KEY_STATE_RELEASE), (KEY_LEFTALT, KEY_STATE_RELEASE)],
                    ],
                )

    def test_netflix_keys_map_to_ctrl_u(self) -> None:
        for raw_nf in (KEY_MACRO2, KEY_MEDIA, KEY_PROG2):
            with self.subTest(raw_nf=raw_nf):
                sink = FakeUInputSink()
                mapper = KeyMapper(sink)
                mapper.handle_event(KeyEvent(code=raw_nf, value=KEY_STATE_PRESS))
                mapper.handle_event(KeyEvent(code=raw_nf, value=KEY_STATE_RELEASE))

                self.assertEqual(
                    sink.events_by_syn,
                    [
                        [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_U, KEY_STATE_PRESS)],
                        [(KEY_U, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
                    ],
                )

    def test_volume_keys_map_to_page_up_and_page_down(self) -> None:
        for raw_key, target_key in (
            (KEY_VOLUMEUP, KEY_PAGEUP),
            (KEY_VOLUMEDOWN, KEY_PAGEDOWN),
        ):
            with self.subTest(raw_key=raw_key):
                sink = FakeUInputSink()
                mapper = KeyMapper(sink)
                mapper.handle_event(KeyEvent(code=raw_key, value=KEY_STATE_PRESS))
                mapper.handle_event(KeyEvent(code=raw_key, value=KEY_STATE_REPEAT))
                mapper.handle_event(KeyEvent(code=raw_key, value=KEY_STATE_RELEASE))

                self.assertEqual(
                    sink.events_by_syn,
                    [
                        [(target_key, KEY_STATE_PRESS)],
                        [(target_key, KEY_STATE_REPEAT)],
                        [(target_key, KEY_STATE_RELEASE)],
                    ],
                )

    def test_combo_repeat_does_not_retrigger_press(self) -> None:
        self.mapper.handle_event(KeyEvent(code=KEY_MUTE, value=KEY_STATE_PRESS))
        self.mapper.handle_event(KeyEvent(code=KEY_MUTE, value=KEY_STATE_REPEAT))
        self.mapper.handle_event(KeyEvent(code=KEY_MUTE, value=KEY_STATE_RELEASE))

        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_C, KEY_STATE_PRESS)],
                [(KEY_C, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
            ],
        )

    def test_release_all_releases_held_combo_main_key_before_modifier(self) -> None:
        self.mapper.handle_event(KeyEvent(code=KEY_MUTE, value=KEY_STATE_PRESS))
        self.mapper.release_all()

        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_C, KEY_STATE_PRESS)],
                [(KEY_C, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
            ],
        )

    def test_back_short_press_emits_esc_tap(self) -> None:
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_PRESS, timestamp=1.0)
        )
        self.assertEqual(self.sink.writes, [])

        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_RELEASE, timestamp=1.3)
        )
        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_ESC, KEY_STATE_PRESS)],
                [(KEY_ESC, KEY_STATE_RELEASE)],
            ],
        )

    def test_back_long_press_via_tick_emits_ctrl_c_and_release_does_not_emit_esc(self) -> None:
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_PRESS, timestamp=1.0)
        )
        self.mapper.tick(1.4)
        self.assertEqual(self.sink.writes, [])

        self.mapper.tick(1.5)
        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_C, KEY_STATE_PRESS)],
                [(KEY_C, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
            ],
        )

        # Further ticks and release must not emit anything else
        self.mapper.tick(2.0)
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_RELEASE, timestamp=2.1)
        )
        self.assertEqual(len(self.sink.events_by_syn), 2)

    def test_back_long_press_via_repeat_event_emits_ctrl_c_once(self) -> None:
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_PRESS, timestamp=1.0)
        )
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_REPEAT, timestamp=1.3)
        )
        self.assertEqual(self.sink.writes, [])

        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_REPEAT, timestamp=1.5)
        )
        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_C, KEY_STATE_PRESS)],
                [(KEY_C, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
            ],
        )

        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_REPEAT, timestamp=1.7)
        )
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_RELEASE, timestamp=1.8)
        )
        self.assertEqual(len(self.sink.events_by_syn), 2)

    def test_back_long_press_via_late_release_without_tick_or_repeat(self) -> None:
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_PRESS, timestamp=1.0)
        )
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_RELEASE, timestamp=1.6)
        )
        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_C, KEY_STATE_PRESS)],
                [(KEY_C, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
            ],
        )

    def test_back_can_be_pressed_again_after_long_press_and_short_press(self) -> None:
        # Long press
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_PRESS, timestamp=1.0)
        )
        self.mapper.tick(1.6)
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_RELEASE, timestamp=1.7)
        )
        # Short press
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_PRESS, timestamp=2.0)
        )
        self.mapper.handle_event(
            KeyEvent(code=KEY_BACK, value=KEY_STATE_RELEASE, timestamp=2.2)
        )
        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_C, KEY_STATE_PRESS)],
                [(KEY_C, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
                [(KEY_ESC, KEY_STATE_PRESS)],
                [(KEY_ESC, KEY_STATE_RELEASE)],
            ],
        )

    def test_evdev_uinput_sink_registers_all_emitted_keycodes(self) -> None:
        captured: dict[str, object] = {}

        class FakeUInput:
            def __init__(self, events=None, name=None) -> None:
                captured["events"] = events
                captured["name"] = name

        fake_evdev = types.ModuleType("evdev")
        fake_evdev.UInput = FakeUInput  # type: ignore[attr-defined]
        old_evdev = sys.modules.get("evdev")
        sys.modules["evdev"] = fake_evdev
        try:
            EvdevUInputSink()
        finally:
            if old_evdev is None:
                sys.modules.pop("evdev", None)
            else:
                sys.modules["evdev"] = old_evdev

        expected_codes = {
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
        }
        registered_events = captured["events"]
        self.assertIsInstance(registered_events, dict)
        self.assertIn(EV_KEY, registered_events)
        self.assertTrue(expected_codes.issubset(set(registered_events[EV_KEY])))


if __name__ == "__main__":
    unittest.main()
