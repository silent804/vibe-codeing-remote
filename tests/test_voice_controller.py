import threading
import unittest

from g9n9n_remote.voice_controller import VoiceController


class TestVoiceController(unittest.TestCase):
    def test_invalid_voice_mode_and_negative_max_recording_raise(self) -> None:
        with self.assertRaises(ValueError):
            VoiceController(voice_mode="invalid", on_dictation=lambda _: None)
        with self.assertRaises(ValueError):
            VoiceController(max_recording_s=-1.0, on_dictation=lambda _: None)

    def test_hold_to_talk_basic_start_and_stop(self) -> None:
        dictation_events: list[bool] = []
        reopen_calls = 0

        def on_reopen() -> None:
            nonlocal reopen_calls
            reopen_calls += 1

        vc = VoiceController(
            voice_mode="hold_to_talk",
            auto_reopen=False,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
            on_reopen_mic=on_reopen,
        )

        vc.handle_atvvoice_state(True, now=10.0)
        vc.handle_atvvoice_state(True, now=10.5)
        vc.handle_atvvoice_state(False, now=12.0)
        vc.handle_atvvoice_state(False, now=12.5)

        self.assertEqual(dictation_events, [True, False])
        self.assertEqual(reopen_calls, 0)
        self.assertFalse(vc.session_active)
        self.assertFalse(vc.dictating)

    def test_hold_to_talk_auto_reopen_while_button_held_flushes_and_reopens(self) -> None:
        dictation_events: list[bool] = []
        reopen_calls = 0

        def on_reopen() -> None:
            nonlocal reopen_calls
            reopen_calls += 1

        vc = VoiceController(
            voice_mode="hold_to_talk",
            auto_reopen=True,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
            on_reopen_mic=on_reopen,
        )

        vc.handle_button_press(now=10.0)
        vc.handle_atvvoice_state(True, now=10.1)
        # Firmware 60s timeout while user is still holding the button
        vc.handle_atvvoice_state(False, now=70.0)
        self.assertEqual(dictation_events, [True, False])
        self.assertEqual(reopen_calls, 1)
        self.assertTrue(vc.session_active)

        # ATVVoice reopens mic
        vc.handle_atvvoice_state(True, now=70.2)
        self.assertEqual(dictation_events, [True, False, True])

        # User releases button
        vc.handle_button_release(now=75.0)
        vc.handle_atvvoice_state(False, now=75.1)
        self.assertEqual(dictation_events, [True, False, True, False])
        self.assertEqual(reopen_calls, 1)
        self.assertFalse(vc.session_active)

    def test_hold_to_talk_auto_reopen_without_button_events_reopens_on_audio_stop(self) -> None:
        dictation_events: list[bool] = []
        reopen_calls = 0

        def on_reopen() -> None:
            nonlocal reopen_calls
            reopen_calls += 1

        vc = VoiceController(
            voice_mode="hold_to_talk",
            auto_reopen=True,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
            on_reopen_mic=on_reopen,
        )

        vc.handle_atvvoice_state(True, now=10.0)
        vc.handle_atvvoice_state(False, now=70.0)

        self.assertEqual(dictation_events, [True, False])
        self.assertEqual(reopen_calls, 1)

    def test_hold_to_talk_auto_reopen_does_not_reopen_on_button_release(self) -> None:
        dictation_events: list[bool] = []
        reopen_calls = 0

        def on_reopen() -> None:
            nonlocal reopen_calls
            reopen_calls += 1

        vc = VoiceController(
            voice_mode="hold_to_talk",
            auto_reopen=True,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
            on_reopen_mic=on_reopen,
        )

        vc.handle_atvvoice_state(True, now=10.0)
        vc.handle_atvvoice_state(False, now=25.0, button_released=True)

        self.assertEqual(dictation_events, [True, False])
        self.assertEqual(reopen_calls, 0)
        self.assertFalse(vc.session_active)

    def test_toggle_mode_button_toggle_starts_and_stops_session(self) -> None:
        dictation_events: list[bool] = []
        vc = VoiceController(
            voice_mode="toggle",
            auto_reopen=False,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
        )

        vc.handle_button_toggle(now=1.0)
        self.assertTrue(vc.session_active)
        self.assertEqual(dictation_events, [True])

        vc.handle_button_toggle(now=5.0)
        self.assertFalse(vc.session_active)
        self.assertEqual(dictation_events, [True, False])

    def test_toggle_mode_button_press_and_release_ignores_release(self) -> None:
        dictation_events: list[bool] = []
        vc = VoiceController(
            voice_mode="toggle",
            auto_reopen=False,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
        )

        vc.handle_button_press(now=1.0)
        vc.handle_button_release(now=1.2)
        self.assertTrue(vc.session_active)
        self.assertEqual(dictation_events, [True])

        vc.handle_button_press(now=5.0)
        vc.handle_button_release(now=5.2)
        self.assertFalse(vc.session_active)
        self.assertEqual(dictation_events, [True, False])

    def test_toggle_mode_audio_start_and_auto_reopen_continues_until_second_toggle(self) -> None:
        dictation_events: list[bool] = []
        reopen_calls = 0

        def on_reopen() -> None:
            nonlocal reopen_calls
            reopen_calls += 1

        vc = VoiceController(
            voice_mode="toggle",
            auto_reopen=True,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
            on_reopen_mic=on_reopen,
        )

        vc.handle_atvvoice_state(True, now=10.0)
        vc.handle_atvvoice_state(False, now=70.0)
        self.assertEqual(dictation_events, [True, False])
        self.assertEqual(reopen_calls, 1)
        self.assertTrue(vc.session_active)

        vc.handle_atvvoice_state(True, now=70.3)
        self.assertEqual(dictation_events, [True, False, True])

        vc.handle_button_toggle(now=80.0)
        vc.handle_atvvoice_state(False, now=80.1)
        self.assertEqual(dictation_events, [True, False, True, False])
        self.assertEqual(reopen_calls, 1)
        self.assertFalse(vc.session_active)

    def test_toggle_mode_without_auto_reopen_stops_on_audio_stop(self) -> None:
        dictation_events: list[bool] = []
        reopen_calls = 0

        def on_reopen() -> None:
            nonlocal reopen_calls
            reopen_calls += 1

        vc = VoiceController(
            voice_mode="toggle",
            auto_reopen=False,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
            on_reopen_mic=on_reopen,
        )

        vc.handle_button_toggle(now=10.0)
        vc.handle_atvvoice_state(False, now=70.0)
        self.assertEqual(dictation_events, [True, False])
        self.assertEqual(reopen_calls, 0)
        self.assertFalse(vc.session_active)

    def test_max_recording_s_stops_dictation_via_tick(self) -> None:
        dictation_events: list[bool] = []
        reopen_calls = 0

        def on_reopen() -> None:
            nonlocal reopen_calls
            reopen_calls += 1

        vc = VoiceController(
            voice_mode="toggle",
            auto_reopen=True,
            max_recording_s=30.0,
            on_dictation=dictation_events.append,
            on_reopen_mic=on_reopen,
        )

        vc.handle_button_toggle(now=100.0)
        vc.tick(129.9)
        self.assertTrue(vc.session_active)
        self.assertEqual(dictation_events, [True])

        vc.tick(130.0)
        self.assertFalse(vc.session_active)
        self.assertEqual(dictation_events, [True, False])

        # Subsequent AUDIO_STOP after timeout should not reopen
        vc.handle_atvvoice_state(False, now=130.1)
        self.assertEqual(reopen_calls, 0)

    def test_max_recording_s_zero_disables_timeout(self) -> None:
        dictation_events: list[bool] = []
        vc = VoiceController(
            voice_mode="toggle",
            auto_reopen=False,
            max_recording_s=0.0,
            on_dictation=dictation_events.append,
        )

        vc.handle_button_toggle(now=100.0)
        vc.tick(10000.0)
        self.assertTrue(vc.session_active)
        self.assertEqual(dictation_events, [True])

    def test_max_recording_s_applies_across_auto_reopen_segments(self) -> None:
        dictation_events: list[bool] = []
        reopen_calls = 0

        def on_reopen() -> None:
            nonlocal reopen_calls
            reopen_calls += 1

        vc = VoiceController(
            voice_mode="toggle",
            auto_reopen=True,
            max_recording_s=90.0,
            on_dictation=dictation_events.append,
            on_reopen_mic=on_reopen,
        )

        vc.handle_atvvoice_state(True, now=100.0)
        vc.handle_atvvoice_state(False, now=160.0)
        vc.handle_atvvoice_state(True, now=160.5)
        vc.tick(189.9)
        self.assertTrue(vc.session_active)

        vc.tick(190.0)
        self.assertFalse(vc.session_active)
        self.assertEqual(dictation_events, [True, False, True, False])
        self.assertEqual(reopen_calls, 1)

    def test_callbacks_are_invoked_without_holding_lock(self) -> None:
        lock_held_during_callback: list[tuple[str, bool]] = []
        vc: VoiceController | None = None

        def check_lock_free(name: str) -> None:
            assert vc is not None
            acquired_in_other_thread = False

            def probe() -> None:
                nonlocal acquired_in_other_thread
                if vc._lock.acquire(blocking=False):
                    acquired_in_other_thread = True
                    vc._lock.release()

            t = threading.Thread(target=probe)
            t.start()
            t.join(timeout=1.0)
            lock_held_during_callback.append((name, not acquired_in_other_thread))

        vc = VoiceController(
            voice_mode="hold_to_talk",
            auto_reopen=True,
            max_recording_s=10.0,
            on_dictation=lambda active: check_lock_free(f"dictation:{active}"),
            on_reopen_mic=lambda: check_lock_free("reopen"),
        )

        vc.handle_button_press(now=1.0)
        vc.handle_atvvoice_state(False, now=2.0)
        vc.handle_button_release(now=3.0)
        vc.handle_button_press(now=10.0)
        vc.tick(20.0)

        self.assertEqual(
            lock_held_during_callback,
            [
                ("dictation:True", False),
                ("dictation:False", False),
                ("reopen", False),
                ("dictation:True", False),
                ("dictation:False", False),
            ],
        )


if __name__ == "__main__":
    unittest.main()
