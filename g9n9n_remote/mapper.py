"""Pure key mapping state machine."""

from collections.abc import Mapping

from g9n9n_remote.events import KeyEvent, VirtualKeyboardSink
from g9n9n_remote.keycodes import (
    KEY_BACK,
    KEY_C,
    KEY_DOWN,
    KEY_ENTER,
    KEY_ESC,
    KEY_HOME,
    KEY_HOMEPAGE,
    KEY_LEFT,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_MACRO1,
    KEY_MACRO2,
    KEY_MEDIA,
    KEY_MUTE,
    KEY_PAGEDOWN,
    KEY_PAGEUP,
    KEY_PROG1,
    KEY_PROG2,
    KEY_RIGHT,
    KEY_SELECT,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_STATE_REPEAT,
    KEY_TAB,
    KEY_U,
    KEY_UP,
    KEY_VOLUMEDOWN,
    KEY_VOLUMEUP,
    KEY_WWW,
)

DEFAULT_KEY_MAP: dict[int, int] = {
    KEY_UP: KEY_UP,
    KEY_DOWN: KEY_DOWN,
    KEY_LEFT: KEY_LEFT,
    KEY_RIGHT: KEY_RIGHT,
    KEY_SELECT: KEY_ENTER,
    KEY_ENTER: KEY_ENTER,
    KEY_VOLUMEUP: KEY_PAGEUP,
    KEY_VOLUMEDOWN: KEY_PAGEDOWN,
}

DEFAULT_COMBO_MAP: dict[int, tuple[int, ...]] = {
    KEY_MUTE: (KEY_LEFTCTRL, KEY_C),
    KEY_HOMEPAGE: (KEY_LEFTSHIFT, KEY_TAB),
    KEY_HOME: (KEY_LEFTSHIFT, KEY_TAB),
    KEY_MACRO1: (KEY_LEFTALT, KEY_TAB),
    KEY_WWW: (KEY_LEFTALT, KEY_TAB),
    KEY_PROG1: (KEY_LEFTALT, KEY_TAB),
    KEY_MACRO2: (KEY_LEFTCTRL, KEY_U),
    KEY_MEDIA: (KEY_LEFTCTRL, KEY_U),
    KEY_PROG2: (KEY_LEFTCTRL, KEY_U),
}

DEFAULT_LONG_PRESS_THRESHOLD = 0.5


class KeyMapper:
    """Translates raw remote KeyEvents into virtual keyboard actions."""

    def __init__(
        self,
        sink: VirtualKeyboardSink,
        key_map: Mapping[int, int] | None = None,
        combo_map: Mapping[int, tuple[int, ...]] | None = None,
        long_press_threshold: float = DEFAULT_LONG_PRESS_THRESHOLD,
    ) -> None:
        self._sink = sink
        self._key_map = DEFAULT_KEY_MAP if key_map is None else dict(key_map)
        self._combo_map = DEFAULT_COMBO_MAP if combo_map is None else dict(combo_map)
        self._long_press_threshold = long_press_threshold
        self._pressed_keys: list[int] = []
        self._back_pressed_at: float | None = None
        self._back_long_triggered = False

    def handle_event(self, event: KeyEvent) -> None:
        """Process a single KeyEvent and emit mapped virtual key events."""
        if event.code == KEY_BACK:
            self._handle_back(event)
            return

        combo = self._combo_map.get(event.code)
        if combo is not None:
            self._handle_combo(combo, event.value)
            return

        target_code = self._key_map.get(event.code)
        if target_code is not None:
            self._handle_single_key(target_code, event.value)

    def tick(self, now: float) -> None:
        """Advance time-based state (e.g. Back button long-press threshold)."""
        if (
            self._back_pressed_at is not None
            and not self._back_long_triggered
            and (now - self._back_pressed_at) >= self._long_press_threshold
        ):
            self._emit_tap((KEY_LEFTCTRL, KEY_C))
            self._back_long_triggered = True

    def release_all(self) -> None:
        """Release all currently pressed virtual keys and sync."""
        self._back_pressed_at = None
        self._back_long_triggered = False
        if not self._pressed_keys:
            return
        for code in reversed(self._pressed_keys):
            self._sink.write_key(code, KEY_STATE_RELEASE)
        self._sink.syn()
        self._pressed_keys.clear()

    def _handle_single_key(self, target_code: int, value: int) -> None:
        if value == KEY_STATE_PRESS:
            self._sink.write_key(target_code, KEY_STATE_PRESS)
            self._sink.syn()
            if target_code not in self._pressed_keys:
                self._pressed_keys.append(target_code)
        elif value == KEY_STATE_REPEAT:
            self._sink.write_key(target_code, KEY_STATE_REPEAT)
            self._sink.syn()
        elif value == KEY_STATE_RELEASE:
            self._sink.write_key(target_code, KEY_STATE_RELEASE)
            self._sink.syn()
            if target_code in self._pressed_keys:
                self._pressed_keys.remove(target_code)

    def _handle_combo(self, combo: tuple[int, ...], value: int) -> None:
        if value == KEY_STATE_PRESS:
            for code in combo:
                self._sink.write_key(code, KEY_STATE_PRESS)
                if code not in self._pressed_keys:
                    self._pressed_keys.append(code)
            self._sink.syn()
        elif value == KEY_STATE_RELEASE:
            for code in reversed(combo):
                self._sink.write_key(code, KEY_STATE_RELEASE)
                if code in self._pressed_keys:
                    self._pressed_keys.remove(code)
            self._sink.syn()

    def _handle_back(self, event: KeyEvent) -> None:
        if event.value == KEY_STATE_PRESS:
            if self._back_pressed_at is None:
                self._back_pressed_at = event.timestamp
                self._back_long_triggered = False
        elif event.value == KEY_STATE_REPEAT:
            self.tick(event.timestamp)
        elif event.value == KEY_STATE_RELEASE:
            if self._back_pressed_at is None:
                return
            self.tick(event.timestamp)
            if not self._back_long_triggered:
                self._emit_tap((KEY_ESC,))
            self._back_pressed_at = None
            self._back_long_triggered = False

    def _emit_tap(self, codes: tuple[int, ...]) -> None:
        for code in codes:
            self._sink.write_key(code, KEY_STATE_PRESS)
        self._sink.syn()
        for code in reversed(codes):
            self._sink.write_key(code, KEY_STATE_RELEASE)
        self._sink.syn()
