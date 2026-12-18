"""Tests for dynamic PipeWire microphone discovery and switching."""

import unittest

from g9n9n_remote.mic_switcher import (
    MicSwitcherError,
    PipeWireSource,
    list_pipewire_sources,
    parse_wpctl_sources,
    set_default_source,
    toggle_microphone,
)
from g9n9n_remote.system import CommandResult

SAMPLE_WPCTL_STATUS = """\
PipeWire 'pipewire-0' [1.0.5, user@workstation, cookie:392018472]
 └─ Clients:
        31. WirePlumber                         [1.0.5, user@workstation, pid:1820]
        32. pipewire                            [1.0.5, user@workstation, pid:1821]

Audio
 ├─ Devices:
 │      42. Built-in Audio                      [alsa]
 │      43. Chromecast Remote                   [bluez5]
 │
 ├─ Sinks:
 │  *   47. Built-in Audio Analog Stereo        [vol: 0.45]
 │
 ├─ Sources:
 │  *   48. Built-in Audio Analog Stereo        [vol: 1.00]
 │      63. Chromecast Remote                   [vol: 1.00]
 │      71. USB Condenser Mic                   [vol: 0.85 MUTED]
 │
 ├─ Filters:
 │      80. echo-cancel-source
 │
 └─ Streams:
        88. atvvoice
             89. output_FL       > Built-in Audio:playback_FL

Video
 ├─ Devices:
 │      50. Integrated Camera                   [v4l2]
"""


class ScriptedCommandRunner:
    """Fake CommandRunner returning scripted CommandResults per command."""

    def __init__(self, responses: list[CommandResult]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[tuple[str, ...], float | None]] = []

    def run(self, cmd: list[str] | tuple[str, ...], timeout: float | None = 5.0) -> CommandResult:
        self.calls.append((tuple(cmd), timeout))
        if not self._responses:
            raise AssertionError(f"Unexpected command call: {cmd}")
        return self._responses.pop(0)


class TestParseWpctlSources(unittest.TestCase):
    def test_parses_real_wpctl_status_sources_section(self) -> None:
        sources = parse_wpctl_sources(SAMPLE_WPCTL_STATUS)
        self.assertEqual(
            sources,
            [
                PipeWireSource(
                    node_id=48,
                    name="Built-in Audio Analog Stereo",
                    is_default=True,
                    is_remote=False,
                ),
                PipeWireSource(
                    node_id=63,
                    name="Chromecast Remote",
                    is_default=False,
                    is_remote=True,
                ),
                PipeWireSource(
                    node_id=71,
                    name="USB Condenser Mic",
                    is_default=False,
                    is_remote=False,
                ),
            ],
        )

    def test_identifies_atvvoice_as_remote_when_sources_is_last_section(self) -> None:
        output = """\
Audio
 ├─ Sinks:
 │  *   47. Built-in Audio Analog Stereo        [vol: 0.45]
 │
 └─ Sources:
        48. Built-in Audio Analog Stereo        [vol: 1.00]
    *   91. atvvoice

Video
 └─ Devices:
"""
        sources = parse_wpctl_sources(output)
        self.assertEqual(
            sources,
            [
                PipeWireSource(48, "Built-in Audio Analog Stereo", False, False),
                PipeWireSource(91, "atvvoice", True, True),
            ],
        )

    def test_returns_empty_list_when_no_sources_section(self) -> None:
        self.assertEqual(parse_wpctl_sources("Audio\n ├─ Sinks:\n"), [])


class TestMicSwitcherCommands(unittest.TestCase):
    def test_list_pipewire_sources_raises_on_wpctl_failure(self) -> None:
        runner = ScriptedCommandRunner(
            [CommandResult(args=("wpctl", "status"), returncode=1, stdout="", stderr="Could not connect")]
        )
        with self.assertRaises(MicSwitcherError):
            list_pipewire_sources(runner)

    def test_set_default_source_invokes_wpctl_set_default(self) -> None:
        runner = ScriptedCommandRunner(
            [CommandResult(args=("wpctl", "set-default", "63"), returncode=0, stdout="", stderr="")]
        )
        set_default_source(runner, 63)
        self.assertEqual(runner.calls[0][0], ("wpctl", "set-default", "63"))

    def test_set_default_source_raises_on_failure(self) -> None:
        runner = ScriptedCommandRunner(
            [CommandResult(args=("wpctl", "set-default", "63"), returncode=1, stdout="", stderr="bad id")]
        )
        with self.assertRaises(MicSwitcherError):
            set_default_source(runner, 63)

    def test_toggle_microphone_switches_from_pc_mic_to_remote_and_notifies(self) -> None:
        runner = ScriptedCommandRunner(
            [
                CommandResult(args=("wpctl", "status"), returncode=0, stdout=SAMPLE_WPCTL_STATUS, stderr=""),
                CommandResult(args=("wpctl", "set-default", "63"), returncode=0, stdout="", stderr=""),
                CommandResult(args=("notify-send",), returncode=0, stdout="", stderr=""),
            ]
        )
        target = toggle_microphone(runner, notify=True)
        self.assertEqual(
            target,
            PipeWireSource(node_id=63, name="Chromecast Remote", is_default=True, is_remote=True),
        )
        self.assertEqual(runner.calls[0][0], ("wpctl", "status"))
        self.assertEqual(runner.calls[1][0], ("wpctl", "set-default", "63"))
        self.assertEqual(runner.calls[2][0][0], "notify-send")
        self.assertIn("Chromecast Remote", " ".join(runner.calls[2][0]))

    def test_toggle_microphone_switches_from_remote_to_pc_mic_without_notify(self) -> None:
        remote_default_output = SAMPLE_WPCTL_STATUS.replace(
            " │  *   48. Built-in Audio Analog Stereo",
            " │      48. Built-in Audio Analog Stereo",
        ).replace(
            " │      63. Chromecast Remote",
            " │  *   63. Chromecast Remote",
        )
        runner = ScriptedCommandRunner(
            [
                CommandResult(args=("wpctl", "status"), returncode=0, stdout=remote_default_output, stderr=""),
                CommandResult(args=("wpctl", "set-default", "48"), returncode=0, stdout="", stderr=""),
            ]
        )
        target = toggle_microphone(runner, notify=False)
        self.assertEqual(
            target,
            PipeWireSource(node_id=48, name="Built-in Audio Analog Stereo", is_default=True, is_remote=False),
        )
        self.assertEqual(len(runner.calls), 2)
        self.assertEqual(runner.calls[1][0], ("wpctl", "set-default", "48"))

    def test_toggle_prefers_digital_microphone_over_stereo_jack(self) -> None:
        wpctl_with_stereo_and_digital = """\
Audio
 ├─ Sources:
 │      63. HDA Audio Stereo Microphone [vol: 1.00]
 │      64. HDA Audio Digital Microphone [vol: 0.70]
 │  *  103. Chromecast Remote [vol: 1.00]
"""
        runner = ScriptedCommandRunner(
            [
                CommandResult(args=("wpctl", "status"), returncode=0, stdout=wpctl_with_stereo_and_digital, stderr=""),
                CommandResult(args=("wpctl", "set-default", "64"), returncode=0, stdout="", stderr=""),
            ]
        )
        target = toggle_microphone(runner, notify=False)
        self.assertEqual(target.node_id, 64)
        self.assertIn("Digital Microphone", target.name)

    def test_toggle_microphone_raises_when_remote_missing(self) -> None:
        no_remote = """\
Audio
 ├─ Sources:
 │  *   48. Built-in Audio Analog Stereo        [vol: 1.00]
"""
        runner = ScriptedCommandRunner(
            [CommandResult(args=("wpctl", "status"), returncode=0, stdout=no_remote, stderr="")]
        )
        with self.assertRaises(MicSwitcherError):
            toggle_microphone(runner)

    def test_toggle_microphone_raises_when_pc_mic_missing(self) -> None:
        only_remote = """\
Audio
 ├─ Sources:
 │  *   63. Chromecast Remote                   [vol: 1.00]
"""
        runner = ScriptedCommandRunner(
            [CommandResult(args=("wpctl", "status"), returncode=0, stdout=only_remote, stderr="")]
        )
        with self.assertRaises(MicSwitcherError):
            toggle_microphone(runner)

    def test_make_switch_mic_handler_runs_safely_and_does_not_raise_on_error(self) -> None:
        import time

        from g9n9n_remote.__main__ import make_switch_mic_handler

        runner = ScriptedCommandRunner(
            [CommandResult(args=("wpctl", "status"), returncode=1, stdout="", stderr="no pipewire")]
        )
        handler = make_switch_mic_handler(runner)
        handler()
        for _ in range(50):
            if runner.calls:
                break
            time.sleep(0.01)
        self.assertEqual(len(runner.calls), 1)


if __name__ == "__main__":
    unittest.main()
