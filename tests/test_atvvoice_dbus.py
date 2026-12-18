import unittest

from g9n9n_remote.atvvoice_dbus import (
    parse_atvvoice_journal_line,
    parse_mic_state_changed_line,
    reopen_atvvoice_mic,
)
from g9n9n_remote.system import CommandResult


class TestAtvvoiceDbus(unittest.TestCase):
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

    def test_parses_open_and_active_states(self) -> None:
        self.assertTrue(
            parse_mic_state_changed_line(
                "/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('open',)"
            )
        )
        self.assertTrue(
            parse_mic_state_changed_line(
                "/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('active',)"
            )
        )

    def test_parses_closed_and_idle_states(self) -> None:
        self.assertFalse(
            parse_mic_state_changed_line(
                "/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('closed',)"
            )
        )
        self.assertFalse(
            parse_mic_state_changed_line(
                "/org/atvvoice/Daemon: org.atvvoice.Daemon.MicStateChanged ('idle',)"
            )
        )

    def test_ignores_unrelated_dbus_lines(self) -> None:
        self.assertIsNone(
            parse_mic_state_changed_line(
                "/org/atvvoice/Daemon: org.freedesktop.DBus.Properties.PropertiesChanged ('org.atvvoice.Daemon',)"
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


if __name__ == "__main__":
    unittest.main()
