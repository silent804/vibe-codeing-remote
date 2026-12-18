import unittest

from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import (
    KEY_ASSISTANT,
    KEY_DOWN,
    KEY_ENTER,
    KEY_LEFT,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_RIGHT,
    KEY_SEARCH,
    KEY_SELECT,
    KEY_SPACE,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_STATE_REPEAT,
    KEY_UP,
    KEY_VOICECOMMAND,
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


if __name__ == "__main__":
    unittest.main()
