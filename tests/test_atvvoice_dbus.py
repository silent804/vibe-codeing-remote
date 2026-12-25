import os
import threading
import unittest
from unittest.mock import MagicMock, patch

from g9n9n_remote.atvvoice_dbus import (
    parse_atvvoice_dbus_line,
    parse_atvvoice_journal_event,
    parse_atvvoice_journal_line,
    reopen_atvvoice_mic,
    watch_atvvoice_mic,
)
from g9n9n_remote.system import CommandResult


class TestAtvvoiceDbus(unittest.TestCase):
    def test_parses_journal_event_button_release_flag(self) -> None:
        self.assertEqual(
            parse_atvvoice_journal_event(
                "2026-12-18T16:29:39Z  INFO atvvoice::atvv: AUDIO_START (reason=HoldToTalk)"
            ),
            (True, False),
        )
        self.assertEqual(
            parse_atvvoice_journal_event(
                "2026-12-18T16:29:42Z  INFO atvvoice::atvv: AUDIO_STOP (reason=HttButtonRelease)"
            ),
            (False, True),
        )
        self.assertEqual(
            parse_atvvoice_journal_event(
                "2026-12-18T16:29:42Z  INFO atvvoice::atvv: AUDIO_STOP (reason=Timeout)"
            ),
            (False, False),
        )
    def test_parses_journal_audio_start_and_stop(self) -> None:
        self.assertTrue(
            parse_atvvoice_journal_line(
                "2026-12-18T16:29:39.357308Z  INFO atvvoice::atvv: AUDIO_START (reason=HoldToTalk, codec=Adpcm16kHz, stream_id=StreamId(10))"
            )
        )
        self.assertFalse(
            parse_atvvoice_journal_line(
                "2026-12-18T16:29:42.530541Z  INFO atvvoice::atvv: AUDIO_STOP (reason=HttButtonRelease)"
            )
        )
        self.assertIsNone(
            parse_atvvoice_journal_line(
                "2026-12-18T16:22:58.044819Z  INFO atvvoice::pw: PipeWire source running"
            )
        )

    def test_reopen_atvvoice_mic_invokes_busctl_mic_open(self) -> None:
        recorded: list[tuple[str, ...]] = []

        class FakeRunner:
            def run(self, cmd, timeout=5.0):
                recorded.append(tuple(cmd))
                return CommandResult(args=tuple(cmd), returncode=0, stdout="", stderr="")

        result = reopen_atvvoice_mic(FakeRunner())
        self.assertTrue(result.ok)
        self.assertEqual(
            recorded,
            [
                (
                    "busctl",
                    "--user",
                    "call",
                    "org.atvvoice.chromecast-remote",
                    "/org/atvvoice/Daemon",
                    "org.atvvoice.Daemon",
                    "MicOpen",
                )
            ],
        )

    def test_parses_dbus_mic_state_changed_signal(self) -> None:
        self.assertEqual(
            parse_atvvoice_dbus_line(
                "/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('streaming',)"
            ),
            (True, False),
        )
        self.assertEqual(
            parse_atvvoice_dbus_line(
                "/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('connected',)"
            ),
            (False, True),
        )
        self.assertEqual(
            parse_atvvoice_dbus_line(
                "/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('disconnected',)"
            ),
            (False, True),
        )
        self.assertIsNone(
            parse_atvvoice_dbus_line(
                "/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('opening',)"
            )
        )
        self.assertIsNone(
            parse_atvvoice_dbus_line(
                "Monitoring signals on object /org/atvvoice/Daemon"
            )
        )

    def test_watch_atvvoice_mic_polls_and_terminates_promptly_on_stop(self) -> None:
        read_fd, write_fd = os.pipe()
        stdout_file = os.fdopen(read_fd, "r", encoding="utf-8", buffering=1)
        events: list[bool] = []
        stop_event = threading.Event()

        fake_proc = MagicMock()
        fake_proc.stdout = stdout_file
        fake_proc.poll.return_value = None

        def terminate_side_effect() -> None:
            fake_proc.poll.return_value = -15

        fake_proc.terminate.side_effect = terminate_side_effect

        def which_journal_only(name: str) -> str | None:
            if name == "journalctl":
                return "/usr/bin/journalctl"
            return None

        with (
            patch("g9n9n_remote.atvvoice_dbus.shutil.which", side_effect=which_journal_only),
            patch("g9n9n_remote.atvvoice_dbus.subprocess.Popen", return_value=fake_proc),
        ):
            worker = threading.Thread(
                target=watch_atvvoice_mic,
                args=(events.append, stop_event),
                kwargs={"start_debounce_s": 0.0, "stop_debounce_s": 0.0},
                daemon=True,
            )
            worker.start()
            os.write(write_fd, b"INFO atvvoice::atvv: AUDIO_START\n")
            # Wait briefly for line to be processed, then stop while pipe is still open
            deadline = threading.Event()
            deadline.wait(0.15)
            stop_event.set()
            worker.join(timeout=1.5)
            is_still_alive = worker.is_alive()

        try:
            os.close(write_fd)
        except OSError:
            pass
        stdout_file.close()

        self.assertFalse(is_still_alive, "watch_atvvoice_mic should exit promptly on stop_event")
        self.assertEqual(events, [True])
        fake_proc.terminate.assert_called_once()

    def test_watch_atvvoice_mic_prefers_dbus_and_debounces_bounce(self) -> None:
        read_fd, write_fd = os.pipe()
        stdout_file = os.fdopen(read_fd, "r", encoding="utf-8", buffering=1)
        events: list[tuple[bool, bool]] = []
        stop_event = threading.Event()

        def on_event(state: bool, button_released: bool = False) -> None:
            events.append((state, button_released))

        fake_proc = MagicMock()
        fake_proc.stdout = stdout_file
        fake_proc.poll.return_value = None
        fake_proc.terminate.side_effect = lambda: setattr(fake_proc.poll, "return_value", -15)

        def which_gdbus(name: str) -> str | None:
            if name == "gdbus":
                return "/usr/bin/gdbus"
            return None

        popen_mock = MagicMock(return_value=fake_proc)
        with (
            patch("g9n9n_remote.atvvoice_dbus.shutil.which", side_effect=which_gdbus),
            patch("g9n9n_remote.atvvoice_dbus.subprocess.Popen", popen_mock),
        ):
            worker = threading.Thread(
                target=watch_atvvoice_mic,
                args=(on_event, stop_event),
                kwargs={"start_debounce_s": 0.06, "stop_debounce_s": 0.08},
                daemon=True,
            )
            worker.start()
            waiter = threading.Event()

            # 1) Phantom 15ms bounce: streaming -> connected should be ignored completely
            os.write(
                write_fd,
                b"/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('streaming',)\n",
            )
            waiter.wait(0.015)
            os.write(
                write_fd,
                b"/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('connected',)\n",
            )
            waiter.wait(0.1)
            self.assertEqual(events, [])

            # 2) Real hold with mid-hold 25ms chatter dropouts (like 15:06:53):
            #    should stay a single (True, False) -> (False, True) session.
            os.write(
                write_fd,
                b"/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('streaming',)\n",
            )
            waiter.wait(0.09)
            os.write(
                write_fd,
                b"/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('connected',)\n",
            )
            waiter.wait(0.025)
            os.write(
                write_fd,
                b"/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('streaming',)\n",
            )
            waiter.wait(0.04)
            os.write(
                write_fd,
                b"/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('connected',)\n",
            )
            waiter.wait(0.024)
            os.write(
                write_fd,
                b"/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('streaming',)\n",
            )
            waiter.wait(0.04)
            os.write(
                write_fd,
                b"/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('connected',)\n",
            )
            waiter.wait(0.13)

            stop_event.set()
            worker.join(timeout=1.5)

        try:
            os.close(write_fd)
        except OSError:
            pass
        stdout_file.close()

        launched_cmd = popen_mock.call_args[0][0]
        self.assertEqual(launched_cmd[0], "/usr/bin/gdbus")
        self.assertEqual(events, [(True, False), (False, True)])

    def test_debounced_emitter_cancel_and_stale_generation_guard(self) -> None:
        from g9n9n_remote.atvvoice_dbus import _DebouncedVoiceEmitter

        events: list[tuple[bool, bool]] = []
        emitter = _DebouncedVoiceEmitter(
            lambda state, button_released=False: events.append((state, button_released)),
            start_debounce_s=0.05,
            stop_debounce_s=0.05,
        )

        # Capture generation, then cancel; invoking stale _commit_start must be a no-op
        emitter.emit(True)
        stale_gen = emitter._generation
        emitter.cancel()
        emitter._commit_start(stale_gen)
        self.assertEqual(events, [])

        # Pending stop merges updated button_released=True
        emitter_immediate = _DebouncedVoiceEmitter(
            lambda state, button_released=False: events.append((state, button_released)),
            start_debounce_s=0.0,
            stop_debounce_s=0.2,
        )
        emitter_immediate.emit(True)
        emitter_immediate.emit(False, button_released=False)
        emitter_immediate.emit(False, button_released=True)
        gen = emitter_immediate._generation
        emitter_immediate._commit_stop(gen)
        self.assertEqual(events, [(True, False), (False, True)])


if __name__ == "__main__":
    unittest.main()
