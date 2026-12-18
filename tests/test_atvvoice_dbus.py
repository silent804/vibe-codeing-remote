import os
import threading
import unittest
from unittest.mock import MagicMock, patch

from g9n9n_remote.atvvoice_dbus import (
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

        with (
            patch("g9n9n_remote.atvvoice_dbus.shutil.which", return_value="/usr/bin/journalctl"),
            patch("g9n9n_remote.atvvoice_dbus.subprocess.Popen", return_value=fake_proc),
        ):
            worker = threading.Thread(
                target=watch_atvvoice_mic,
                args=(events.append, stop_event),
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


if __name__ == "__main__":
    unittest.main()
