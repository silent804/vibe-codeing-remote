"""Watch ATVVoice D-Bus signals (with journal fallback) to trigger voice dictation."""

from collections.abc import Callable
import logging
import re
import select
import shutil
import subprocess
import threading

from g9n9n_remote.system import CommandResult, CommandRunner, SubprocessCommandRunner

_LOGGER = logging.getLogger(__name__)

DEFAULT_START_DEBOUNCE_S = 0.06
DEFAULT_STOP_DEBOUNCE_S = 0.08

_BUS_NAME = "org.atvvoice.chromecast-remote"
_OBJECT_PATH = "/org/atvvoice/Daemon"
_INTERFACE = "org.atvvoice.Daemon"

_BUSCTL_MIC_OPEN_CMD = (
    "busctl",
    "--user",
    "call",
    _BUS_NAME,
    _OBJECT_PATH,
    _INTERFACE,
    "MicOpen",
)

_MIC_STATE_SIGNAL_RE = re.compile(
    r"org\.atvvoice\.Daemon\.MicStateChanged\s+\(\s*['\"]([^'\"]+)['\"]\s*,?\s*\)"
)


def parse_atvvoice_journal_line(line: str) -> bool | None:
    """Parse an atvvoice journal line for AUDIO_START / AUDIO_STOP transitions."""
    if "AUDIO_START" in line:
        return True
    if "AUDIO_STOP" in line or "closing mic" in line:
        return False
    return None


def parse_atvvoice_journal_event(line: str) -> tuple[bool, bool] | None:
    """Return (active, button_released) for atvvoice AUDIO_START / AUDIO_STOP lines."""
    active = parse_atvvoice_journal_line(line)
    if active is None:
        return None
    button_released = (not active) and ("HttButtonRelease" in line)
    return (active, button_released)


def parse_atvvoice_dbus_line(line: str) -> tuple[bool, bool] | None:
    """Return (active, button_released) for gdbus monitor MicStateChanged lines."""
    match = _MIC_STATE_SIGNAL_RE.search(line)
    if match is None:
        return None
    state = match.group(1).strip().lower()
    if state == "streaming":
        return (True, False)
    if state in ("connected", "disconnected"):
        return (False, True)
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


class _DebouncedVoiceEmitter:
    """Apply symmetric start/stop debounce hysteresis to filter button chatter."""

    def __init__(
        self,
        on_voice_active: Callable[..., None],
        start_debounce_s: float,
        stop_debounce_s: float = 0.0,
    ) -> None:
        self._on_voice_active = on_voice_active
        self._start_debounce_s = max(0.0, float(start_debounce_s))
        self._stop_debounce_s = max(0.0, float(stop_debounce_s))
        self._lock = threading.Lock()
        self._generation = 0
        self._pending_start: threading.Timer | None = None
        self._pending_stop: threading.Timer | None = None
        self._pending_stop_released = False
        self._active = False

    def _invoke(self, state: bool, button_released: bool) -> None:
        _LOGGER.info(
            "ATVVoice mic state -> %s (button_released=%s)",
            state,
            button_released,
        )
        try:
            self._on_voice_active(state, button_released=button_released)
        except TypeError:
            self._on_voice_active(state)

    def _commit_start(self, generation: int) -> None:
        with self._lock:
            if generation != self._generation or self._pending_start is None:
                return
            self._pending_start = None
            if self._active:
                return
            self._active = True
        self._invoke(True, False)

    def _commit_stop(self, generation: int) -> None:
        with self._lock:
            if generation != self._generation or self._pending_stop is None:
                return
            button_released = self._pending_stop_released
            self._pending_stop = None
            self._pending_stop_released = False
            if not self._active:
                return
            self._active = False
        self._invoke(False, button_released)

    def emit(self, state: bool, button_released: bool = False) -> None:
        if state:
            start_now = False
            cancelled_dropout = False
            with self._lock:
                if self._pending_stop is not None:
                    self._generation += 1
                    self._pending_stop.cancel()
                    self._pending_stop = None
                    self._pending_stop_released = False
                    cancelled_dropout = True
                elif self._active or self._pending_start is not None:
                    return
                elif self._start_debounce_s <= 0:
                    self._generation += 1
                    self._active = True
                    start_now = True
                else:
                    self._generation += 1
                    generation = self._generation
                    timer = threading.Timer(
                        self._start_debounce_s,
                        self._commit_start,
                        args=(generation,),
                    )
                    timer.daemon = True
                    self._pending_start = timer
                    timer.start()
            if cancelled_dropout:
                _LOGGER.info(
                    "Ignored short ATVVoice mic dropout (<%.0fms)",
                    self._stop_debounce_s * 1000.0,
                )
            elif start_now:
                self._invoke(True, False)
            return

        should_emit_stop = False
        cancelled_bounce = False
        with self._lock:
            if self._pending_start is not None:
                self._generation += 1
                self._pending_start.cancel()
                self._pending_start = None
                cancelled_bounce = True
            elif self._pending_stop is not None:
                self._pending_stop_released = self._pending_stop_released or button_released
            elif self._active:
                if self._stop_debounce_s <= 0:
                    self._generation += 1
                    self._active = False
                    should_emit_stop = True
                else:
                    self._generation += 1
                    generation = self._generation
                    self._pending_stop_released = button_released
                    timer = threading.Timer(
                        self._stop_debounce_s,
                        self._commit_stop,
                        args=(generation,),
                    )
                    timer.daemon = True
                    self._pending_stop = timer
                    timer.start()

        if cancelled_bounce:
            _LOGGER.info(
                "Ignored short ATVVoice mic bounce (<%.0fms)",
                self._start_debounce_s * 1000.0,
            )
        elif should_emit_stop:
            self._invoke(False, button_released)

    def cancel(self) -> None:
        with self._lock:
            self._generation += 1
            if self._pending_start is not None:
                self._pending_start.cancel()
                self._pending_start = None
            if self._pending_stop is not None:
                self._pending_stop.cancel()
                self._pending_stop = None
            self._pending_stop_released = False


def watch_atvvoice_mic(
    on_voice_active: Callable[..., None],
    stop_event: threading.Event,
    *,
    service_unit: str = "atvvoice.service",
    start_debounce_s: float = DEFAULT_START_DEBOUNCE_S,
    stop_debounce_s: float = DEFAULT_STOP_DEBOUNCE_S,
) -> None:
    """Monitor ATVVoice MicStateChanged D-Bus signals (falling back to journalctl)."""
    gdbus_bin = shutil.which("gdbus")
    journalctl_bin = shutil.which("journalctl")
    stdbuf_bin = shutil.which("stdbuf")

    if gdbus_bin is not None:
        cmd = [
            gdbus_bin,
            "monitor",
            "--session",
            "--dest",
            _BUS_NAME,
            "--object-path",
            _OBJECT_PATH,
        ]
        parser = parse_atvvoice_dbus_line
        source_name = "D-Bus MicStateChanged"
    elif journalctl_bin is not None:
        cmd = [journalctl_bin, "--user", "-u", service_unit, "-f", "-n", "0", "-o", "cat"]
        parser = parse_atvvoice_journal_event
        source_name = "journalctl"
    else:
        _LOGGER.warning("Neither gdbus nor journalctl found; ATVVoice mic watcher disabled")
        return

    if stdbuf_bin is not None:
        cmd = [stdbuf_bin, "-oL", *cmd]

    _LOGGER.info(
        "Watching ATVVoice mic state via %s (start_debounce=%.0fms, stop_debounce=%.0fms)",
        source_name,
        start_debounce_s * 1000.0,
        stop_debounce_s * 1000.0,
    )
    emitter = _DebouncedVoiceEmitter(
        on_voice_active,
        start_debounce_s=start_debounce_s,
        stop_debounce_s=stop_debounce_s,
    )

    try:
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
                    fd = proc.stdout.fileno()
                    while not stop_event.is_set():
                        readable, _, _ = select.select([fd], [], [], 0.2)
                        if not readable:
                            continue
                        line = proc.stdout.readline()
                        if not line:
                            break
                        parsed = parser(line)
                        if parsed is not None:
                            state, button_released = parsed
                            emitter.emit(state, button_released=button_released)
            except OSError as exc:
                _LOGGER.warning("ATVVoice %s watcher failed: %s", source_name, exc)
            finally:
                if proc is not None:
                    rc = proc.poll()
                    if rc is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=1.0)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                    elif rc != 0 and not stop_event.is_set():
                        _LOGGER.warning(
                            "ATVVoice %s watcher exited unexpectedly (rc=%s); retrying",
                            source_name,
                            rc,
                        )
                    if proc.stdout is not None:
                        try:
                            proc.stdout.close()
                        except OSError:
                            pass

            if not stop_event.is_set():
                stop_event.wait(2.0)
    finally:
        emitter.cancel()
