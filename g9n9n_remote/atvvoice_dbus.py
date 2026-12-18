"""Watch ATVVoice journal/D-Bus events to trigger voice dictation."""

from collections.abc import Callable
import logging
import shutil
import subprocess
import threading

from g9n9n_remote.system import CommandResult, CommandRunner, SubprocessCommandRunner

_LOGGER = logging.getLogger(__name__)

_BUSCTL_MIC_OPEN_CMD = (
    "busctl",
    "--user",
    "call",
    "org.atvvoice.chromecast-remote",
    "/org/atvvoice/Daemon",
    "org.atvvoice.Daemon",
    "MicOpen",
)

_ACTIVE_STATES = ("open", "active", "start", "recording")
_INACTIVE_STATES = ("clos", "idle", "stop")


def parse_mic_state_changed_line(line: str) -> bool | None:
    """Parse a gdbus monitor line for org.atvvoice.Daemon.MicStateChanged."""
    if "MicStateChanged" not in line:
        return None
    lowered = line.lower()
    if any(token in lowered for token in _ACTIVE_STATES):
        return True
    if any(token in lowered for token in _INACTIVE_STATES):
        return False
    return None


def parse_atvvoice_journal_line(line: str) -> bool | None:
    """Parse an atvvoice journal line for AUDIO_START / AUDIO_STOP transitions."""
    if "AUDIO_START" in line:
        return True
    if "AUDIO_STOP" in line or "closing mic" in line:
        return False
    return None


def reopen_atvvoice_mic(runner: CommandRunner | None = None) -> CommandResult:
    """Call org.atvvoice.Daemon.MicOpen via busctl to continue voice streaming."""
    active_runner = SubprocessCommandRunner() if runner is None else runner
    result = active_runner.run(_BUSCTL_MIC_OPEN_CMD)
    if not result.ok:
        _LOGGER.warning(
            "ATVVoice MicOpen failed (rc=%s): %s",
            result.returncode,
            result.stderr.strip(),
        )
    return result


def watch_atvvoice_mic(
    on_voice_active: Callable[[bool], None],
    stop_event: threading.Event,
    *,
    service_unit: str = "atvvoice.service",
) -> None:
    """Monitor atvvoice.service logs and invoke on_voice_active on mic state changes."""
    journalctl_bin = shutil.which("journalctl")
    if journalctl_bin is None:
        _LOGGER.warning("journalctl not found; ATVVoice mic watcher disabled")
        return

    cmd = [journalctl_bin, "--user", "-u", service_unit, "-f", "-n", "0", "-o", "cat"]
    stdbuf_bin = shutil.which("stdbuf")
    if stdbuf_bin is not None:
        cmd = [stdbuf_bin, "-oL", *cmd]

    while not stop_event.is_set():
        proc: subprocess.Popen[str] | None = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
            if proc.stdout is not None:
                for line in proc.stdout:
                    if stop_event.is_set():
                        break
                    state = parse_atvvoice_journal_line(line)
                    if state is not None:
                        _LOGGER.info("ATVVoice mic state -> %s", state)
                        on_voice_active(state)
        except OSError as exc:
            _LOGGER.warning("ATVVoice journal watcher failed: %s", exc)
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()

        if not stop_event.is_set():
            stop_event.wait(2.0)
