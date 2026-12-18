import unittest

from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import (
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

    def test_on_voice_active_callback_handles_press_repeat_release_and_cleanup(self) -> None:
        calls: list[bool] = []
        mapper = KeyMapper(self.sink, on_voice_active=calls.append)

        mapper.handle_event(KeyEvent(code=KEY_SEARCH, value=KEY_STATE_PRESS))
        mapper.handle_event(KeyEvent(code=KEY_SEARCH, value=KEY_STATE_REPEAT))
        mapper.handle_event(KeyEvent(code=KEY_SEARCH, value=KEY_STATE_RELEASE))
        self.assertEqual(calls, [True, False])
        self.assertEqual(self.sink.events_by_syn, [])

        mapper.handle_event(KeyEvent(code=KEY_SEARCH, value=KEY_STATE_PRESS))
        mapper.release_all()
        self.assertEqual(calls, [True, False, True, False])

    def test_from_config_applies_custom_mappings_and_long_press_threshold(self) -> None:
        from g9n9n_remote.config import AppConfig
        from g9n9n_remote.keycodes import KEY_TV

        switch_calls: list[str] = []
        cfg = AppConfig(
            long_press_threshold_s=1.0,
            button_mappings={
                "mute": "esc",
                "youtube": "ctrl_c",
                "input": "switch_mic",
            },
        )
        mapper = KeyMapper.from_config(
            self.sink,
            cfg,
            on_switch_mic=lambda: switch_calls.append("switched"),
        )

        # Custom mute -> esc
        mapper.handle_event(KeyEvent(code=KEY_MUTE, value=KEY_STATE_PRESS))
        mapper.handle_event(KeyEvent(code=KEY_MUTE, value=KEY_STATE_RELEASE))
        # Custom youtube -> ctrl_c
        mapper.handle_event(KeyEvent(code=KEY_WWW, value=KEY_STATE_PRESS))
        mapper.handle_event(KeyEvent(code=KEY_WWW, value=KEY_STATE_RELEASE))
        # Custom input -> switch_mic callback on press only
        mapper.handle_event(KeyEvent(code=KEY_TV, value=KEY_STATE_PRESS))
        mapper.handle_event(KeyEvent(code=KEY_TV, value=KEY_STATE_RELEASE))
        # Custom long_press_threshold_s=1.0: 0.7s is still short press (Esc)
        mapper.handle_event(KeyEvent(code=KEY_BACK, value=KEY_STATE_PRESS, timestamp=10.0))
        mapper.tick(10.7)
        self.assertEqual(len(self.sink.events_by_syn), 4)
        mapper.handle_event(KeyEvent(code=KEY_BACK, value=KEY_STATE_RELEASE, timestamp=10.8))

        self.assertEqual(switch_calls, ["switched"])
        self.assertEqual(
            self.sink.events_by_syn,
            [
                [(KEY_ESC, KEY_STATE_PRESS)],
                [(KEY_ESC, KEY_STATE_RELEASE)],
                [(KEY_LEFTCTRL, KEY_STATE_PRESS), (KEY_C, KEY_STATE_PRESS)],
                [(KEY_C, KEY_STATE_RELEASE), (KEY_LEFTCTRL, KEY_STATE_RELEASE)],
                [(KEY_ESC, KEY_STATE_PRESS)],
                [(KEY_ESC, KEY_STATE_RELEASE)],
            ],
        )

    def test_key_tv_triggers_on_switch_mic_with_default_config(self) -> None:
        from g9n9n_remote.config import AppConfig
        from g9n9n_remote.keycodes import KEY_TV

        switch_calls: list[str] = []
        mapper = KeyMapper.from_config(
            self.sink,
            AppConfig(),
            on_switch_mic=lambda: switch_calls.append("switched"),
        )

        mapper.handle_event(KeyEvent(code=KEY_TV, value=KEY_STATE_PRESS))
        mapper.handle_event(KeyEvent(code=KEY_TV, value=KEY_STATE_REPEAT))
        mapper.handle_event(KeyEvent(code=KEY_TV, value=KEY_STATE_RELEASE))

        self.assertEqual(switch_calls, ["switched"])
        self.assertEqual(self.sink.events_by_syn, [])

    def test_from_config_parses_custom_hex_hotkey(self) -> None:
        from g9n9n_remote.config import AppConfig
        from g9n9n_remote.keycodes import KEY_ASSISTANT

        mapper = KeyMapper.from_config(
            self.sink,
            AppConfig(hex_hotkey="Ctrl+Shift+U"),
        )
        mapper.handle_event(KeyEvent(code=KEY_ASSISTANT, value=KEY_STATE_PRESS))
        mapper.handle_event(KeyEvent(code=KEY_ASSISTANT, value=KEY_STATE_RELEASE))

        self.assertEqual(
            self.sink.events_by_syn,
            [
                [
                    (KEY_LEFTCTRL, KEY_STATE_PRESS),
                    (KEY_LEFTSHIFT, KEY_STATE_PRESS),
                    (KEY_U, KEY_STATE_PRESS),
                ],
                [
                    (KEY_U, KEY_STATE_RELEASE),
                    (KEY_LEFTSHIFT, KEY_STATE_RELEASE),
                    (KEY_LEFTCTRL, KEY_STATE_RELEASE),
                ],
            ],
        )

    def test_from_config_macro_button_triggers_macro_execution_and_updates_mru(self) -> None:
        from g9n9n_remote.config import AppConfig
        from g9n9n_remote.keycodes import KEY_V
        from g9n9n_remote.macro_runner import CommandMacroRunner
        from g9n9n_remote.system import CommandResult

        class _FakeRunner:
            def __init__(self) -> None:
                self.calls: list[tuple[str, ...]] = []

            def run(self, cmd, timeout: float | None = 5.0) -> CommandResult:
                args = tuple(cmd)
                self.calls.append(args)
                return CommandResult(args=args, returncode=0, stdout="", stderr="")

        cfg = AppConfig(button_mappings={"youtube": "macro:usage"})
        cmd_runner = _FakeRunner()
        macro_runner = CommandMacroRunner(
            runner=cmd_runner,
            sink=self.sink,
            recent_macro_ids=cfg.recent_macro_ids,
        )
        macros_by_id = {m.id: m for m in cfg.macros}

        mapper = KeyMapper.from_config(
            self.sink,
            cfg,
            on_macro=lambda macro_id: macro_runner.execute(macros_by_id[macro_id]),
        )

        mapper.handle_event(KeyEvent(code=KEY_WWW, value=KEY_STATE_PRESS))
        mapper.handle_event(KeyEvent(code=KEY_WWW, value=KEY_STATE_REPEAT))
        mapper.handle_event(KeyEvent(code=KEY_WWW, value=KEY_STATE_RELEASE))

        self.assertEqual(cmd_runner.calls, [("wl-copy", "--", "/usage")])
        self.assertEqual(cfg.recent_macro_ids, ["usage"])
        self.assertEqual(
            self.sink.events_by_syn,
            [
                [
                    (KEY_LEFTCTRL, KEY_STATE_PRESS),
                    (KEY_LEFTSHIFT, KEY_STATE_PRESS),
                    (KEY_V, KEY_STATE_PRESS),
                ],
                [
                    (KEY_V, KEY_STATE_RELEASE),
                    (KEY_LEFTSHIFT, KEY_STATE_RELEASE),
                    (KEY_LEFTCTRL, KEY_STATE_RELEASE),
                ],
                [(KEY_ENTER, KEY_STATE_PRESS)],
                [(KEY_ENTER, KEY_STATE_RELEASE)],
            ],
        )


if __name__ == "__main__":
    unittest.main()
