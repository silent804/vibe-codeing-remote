"""Watch ATVVoice D-Bus MicStateChanged signals to trigger voice dictation."""

from collections.abc import Callable
import logging
import shutil
import subprocess
import threading

_LOGGER = logging.getLogger(__name__)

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


def watch_atvvoice_mic(
    on_voice_active: Callable[[bool], None],
    stop_event: threading.Event,
    *,
    bus_dest: str = "org.atvvoice.chromecast-remote",
) -> None:
    """Monitor ATVVoice D-Bus signals and invoke on_voice_active on state changes."""
    gdbus_bin = shutil.which("gdbus")
    if gdbus_bin is None:
        _LOGGER.warning("gdbus not found; ATVVoice D-Bus mic watcher disabled")
        return
    stdbuf_bin = shutil.which("stdbuf")
    cmd = [gdbus_bin, "monitor", "--session", "--dest", bus_dest]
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
                    state = parse_mic_state_changed_line(line)
                    if state is not None:
                        _LOGGER.info("ATVVoice MicStateChanged -> %s", state)
                        on_voice_active(state)
        except OSError as exc:
            _LOGGER.warning("ATVVoice D-Bus monitor failed: %s", exc)
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()

        if not stop_event.is_set():
            stop_event.wait(2.0)
