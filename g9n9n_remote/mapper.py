"""Pure key mapping state machine."""

from collections.abc import Mapping

from g9n9n_remote.events import KeyEvent, VirtualKeyboardSink
from g9n9n_remote.keycodes import (
    KEY_DOWN,
    KEY_ENTER,
    KEY_LEFT,
    KEY_RIGHT,
    KEY_SELECT,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_STATE_REPEAT,
    KEY_UP,
)

DEFAULT_KEY_MAP: dict[int, int] = {
    KEY_UP: KEY_UP,
    KEY_DOWN: KEY_DOWN,
    KEY_LEFT: KEY_LEFT,
    KEY_RIGHT: KEY_RIGHT,
    KEY_SELECT: KEY_ENTER,
    KEY_ENTER: KEY_ENTER,
}


class KeyMapper:
    """Translates raw remote KeyEvents into virtual keyboard actions."""

    def __init__(
        self,
        sink: VirtualKeyboardSink,
        key_map: Mapping[int, int] | None = None,
    ) -> None:
        self._sink = sink
        self._key_map = DEFAULT_KEY_MAP if key_map is None else dict(key_map)
        self._pressed_keys: set[int] = set()

    def handle_event(self, event: KeyEvent) -> None:
        """Process a single KeyEvent and emit mapped virtual key events."""
        target_code = self._key_map.get(event.code)
        if target_code is None:
            return

        if event.value == KEY_STATE_PRESS:
            self._sink.write_key(target_code, KEY_STATE_PRESS)
            self._sink.syn()
            self._pressed_keys.add(target_code)
        elif event.value == KEY_STATE_REPEAT:
            self._sink.write_key(target_code, KEY_STATE_REPEAT)
            self._sink.syn()
        elif event.value == KEY_STATE_RELEASE:
            self._sink.write_key(target_code, KEY_STATE_RELEASE)
            self._sink.syn()
            self._pressed_keys.discard(target_code)

    def release_all(self) -> None:
        """Release all currently pressed virtual keys and sync."""
        if not self._pressed_keys:
            return
        for code in sorted(self._pressed_keys):
            self._sink.write_key(code, KEY_STATE_RELEASE)
        self._sink.syn()
        self._pressed_keys.clear()
