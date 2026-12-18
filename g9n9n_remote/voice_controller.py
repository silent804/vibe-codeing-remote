"""Voice dictation state machine supporting hold-to-talk, toggle, and auto-reopen."""

from __future__ import annotations

from collections.abc import Callable
import threading
import time

from g9n9n_remote.config import VALID_VOICE_MODES


class VoiceController:
    """Coordinate voice dictation sessions across button events, ATVVoice, and timeouts."""

    def __init__(
        self,
        voice_mode: str = "hold_to_talk",
        auto_reopen: bool = False,
        max_recording_s: float = 0.0,
        on_dictation: Callable[[bool], None] | None = None,
        on_reopen_mic: Callable[[], None] | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if voice_mode not in VALID_VOICE_MODES:
            raise ValueError(
                f"voice_mode must be one of {VALID_VOICE_MODES}, got {voice_mode!r}"
            )
        if max_recording_s < 0:
            raise ValueError(
                f"max_recording_s must be >= 0, got {max_recording_s}"
            )

        self._voice_mode = voice_mode
        self._auto_reopen = auto_reopen
        self._max_recording_s = float(max_recording_s)
        self._on_dictation = on_dictation if on_dictation is not None else (lambda _: None)
        self._on_reopen_mic = on_reopen_mic if on_reopen_mic is not None else (lambda: None)
        self._clock = clock

        self._lock = threading.RLock()
        self._session_active = False
        self._dictating = False
        self._started_at: float | None = None
        self._button_held: bool | None = None

    @property
    def voice_mode(self) -> str:
        return self._voice_mode

    @property
    def auto_reopen(self) -> bool:
        return self._auto_reopen

    @property
    def max_recording_s(self) -> float:
        return self._max_recording_s

    @property
    def session_active(self) -> bool:
        with self._lock:
            return self._session_active

    @property
    def dictating(self) -> bool:
        with self._lock:
            return self._dictating

    def handle_button_event(self, active: bool, now: float | None = None) -> None:
        """Handle a voice button press (True) or release (False)."""
        if active:
            self.handle_button_press(now=now)
        else:
            self.handle_button_release(now=now)

    def handle_button_press(self, now: float | None = None) -> None:
        """Handle physical voice button press."""
        dictation_event: bool | None = None
        with self._lock:
            ts = self._clock() if now is None else now
            if self._voice_mode == "toggle":
                dictation_event = self._toggle_locked(ts)
            else:
                self._button_held = True
                dictation_event = self._start_dictation(ts)
        if dictation_event is not None:
            self._on_dictation(dictation_event)

    def handle_button_release(self, now: float | None = None) -> None:
        """Handle physical voice button release."""
        dictation_event: bool | None = None
        with self._lock:
            if self._voice_mode == "toggle":
                return
            self._button_held = False
            dictation_event = self._end_session()
        if dictation_event is not None:
            self._on_dictation(dictation_event)

    def handle_button_toggle(self, now: float | None = None) -> None:
        """Toggle an active voice dictation session."""
        dictation_event: bool | None = None
        with self._lock:
            ts = self._clock() if now is None else now
            if self._voice_mode == "hold_to_talk":
                if self._session_active:
                    self._button_held = False
                    dictation_event = self._end_session()
                else:
                    self._button_held = True
                    dictation_event = self._start_dictation(ts)
            else:
                dictation_event = self._toggle_locked(ts)
        if dictation_event is not None:
            self._on_dictation(dictation_event)

    def handle_atvvoice_state(
        self,
        active: bool,
        now: float | None = None,
        *,
        button_released: bool = False,
    ) -> None:
        """Handle ATVVoice AUDIO_START (True) or AUDIO_STOP (False) transitions."""
        dictation_event: bool | None = None
        should_reopen = False
        with self._lock:
            ts = self._clock() if now is None else now
            if active:
                dictation_event = self._start_dictation(ts)
            elif not self._session_active:
                dictation_event = self._stop_dictation()
            else:
                should_reopen = self._auto_reopen and (
                    self._voice_mode == "toggle"
                    or (self._button_held is not False and not button_released)
                )
                if should_reopen:
                    dictation_event = self._stop_dictation()
                else:
                    dictation_event = self._end_session()
        if dictation_event is not None:
            self._on_dictation(dictation_event)
        if should_reopen:
            self._on_reopen_mic()

    def tick(self, now: float | None = None) -> None:
        """Enforce max_recording_s limit when a session is active."""
        dictation_event: bool | None = None
        with self._lock:
            if (
                not self._session_active
                or self._max_recording_s <= 0
                or self._started_at is None
            ):
                return
            ts = self._clock() if now is None else now
            if (ts - self._started_at) >= self._max_recording_s:
                if self._voice_mode == "hold_to_talk":
                    self._button_held = False
                dictation_event = self._end_session()
        if dictation_event is not None:
            self._on_dictation(dictation_event)

    def _toggle_locked(self, now: float) -> bool | None:
        if self._session_active:
            return self._end_session()
        return self._start_dictation(now)

    def _start_dictation(self, now: float) -> bool | None:
        if not self._session_active:
            self._session_active = True
            self._started_at = now
        if not self._dictating:
            self._dictating = True
            return True
        return None

    def _stop_dictation(self) -> bool | None:
        if self._dictating:
            self._dictating = False
            return False
        return None

    def _end_session(self) -> bool | None:
        self._session_active = False
        self._started_at = None
        return self._stop_dictation()
