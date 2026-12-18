"""Pure key mapping state machine."""

from collections.abc import Mapping
from dataclasses import dataclass

from g9n9n_remote.events import KeyEvent, VirtualKeyboardSink
from g9n9n_remote.keycodes import (
    KEY_ASSISTANT,
    KEY_DOWN,
    KEY_ENTER,
    KEY_LEFT,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_RIGHT,
    KEY_SEARCH,
    KEY_SELECT,
    KEY_SPACE,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_STATE_REPEAT,
    KEY_UP,
    KEY_VOICECOMMAND,
)


@dataclass(frozen=True, slots=True)
class KeyCombo:
    """Virtual keyboard key with optional modifier keys pressed before it."""

    key: int
    modifiers: tuple[int, ...] = ()


KeyMapping = int | KeyCombo

VOICE_HOTKEY = KeyCombo(key=KEY_SPACE, modifiers=(KEY_LEFTCTRL, KEY_LEFTALT))

DEFAULT_KEY_MAP: dict[int, KeyMapping] = {
    KEY_UP: KEY_UP,
    KEY_DOWN: KEY_DOWN,
    KEY_LEFT: KEY_LEFT,
    KEY_RIGHT: KEY_RIGHT,
    KEY_SELECT: KEY_ENTER,
    KEY_ENTER: KEY_ENTER,
    KEY_ASSISTANT: VOICE_HOTKEY,
    KEY_SEARCH: VOICE_HOTKEY,
    KEY_VOICECOMMAND: VOICE_HOTKEY,
}


class KeyMapper:
    """Translates raw remote KeyEvents into virtual keyboard actions."""

    def __init__(
        self,
        sink: VirtualKeyboardSink,
        key_map: Mapping[int, KeyMapping] | None = None,
    ) -> None:
        self._sink = sink
        self._key_map = DEFAULT_KEY_MAP if key_map is None else dict(key_map)
        self._pressed_keys: list[int] = []

    def handle_event(self, event: KeyEvent) -> None:
        """Process a single KeyEvent and emit mapped virtual key events."""
        target = self._key_map.get(event.code)
        if target is None:
            return

        combo = target if isinstance(target, KeyCombo) else KeyCombo(key=target)

        if event.value == KEY_STATE_PRESS:
            for mod in combo.modifiers:
                self._sink.write_key(mod, KEY_STATE_PRESS)
                self._track_press(mod)
            self._sink.write_key(combo.key, KEY_STATE_PRESS)
            self._track_press(combo.key)
            self._sink.syn()
        elif event.value == KEY_STATE_REPEAT:
            self._sink.write_key(combo.key, KEY_STATE_REPEAT)
            self._sink.syn()
        elif event.value == KEY_STATE_RELEASE:
            self._sink.write_key(combo.key, KEY_STATE_RELEASE)
            self._track_release(combo.key)
            for mod in reversed(combo.modifiers):
                self._sink.write_key(mod, KEY_STATE_RELEASE)
                self._track_release(mod)
            self._sink.syn()

    def release_all(self) -> None:
        """Release all currently pressed virtual keys and modifiers in reverse order."""
        if not self._pressed_keys:
            return
        for code in reversed(self._pressed_keys):
            self._sink.write_key(code, KEY_STATE_RELEASE)
        self._sink.syn()
        self._pressed_keys.clear()

    def _track_press(self, code: int) -> None:
        if code not in self._pressed_keys:
            self._pressed_keys.append(code)

    def _track_release(self, code: int) -> None:
        if code in self._pressed_keys:
            self._pressed_keys.remove(code)
