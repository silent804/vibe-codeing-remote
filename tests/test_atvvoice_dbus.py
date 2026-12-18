import unittest

from g9n9n_remote.atvvoice_dbus import parse_mic_state_changed_line


class TestAtvvoiceDbus(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
