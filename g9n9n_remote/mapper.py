"""Pure key mapping state machine."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from g9n9n_remote.events import KeyEvent, VirtualKeyboardSink
from g9n9n_remote.keycodes import (
    KEY_ASSISTANT,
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
    KEY_SEARCH,
    KEY_SELECT,
    KEY_SPACE,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_STATE_REPEAT,
    KEY_TAB,
    KEY_U,
    KEY_UP,
    KEY_VOICECOMMAND,
    KEY_VOLUMEDOWN,
    KEY_VOLUMEUP,
    KEY_WWW,
)


@dataclass(frozen=True, slots=True)
class KeyCombo:
    """Virtual keyboard key with optional modifier keys pressed before it."""

    key: int
    modifiers: tuple[int, ...] = ()
    allow_repeat: bool = True


KeyMapping = int | KeyCombo

VOICE_HOTKEY = KeyCombo(key=KEY_SPACE, modifiers=(KEY_LEFTCTRL, KEY_LEFTALT))
CTRL_C_COMBO = KeyCombo(key=KEY_C, modifiers=(KEY_LEFTCTRL,), allow_repeat=False)
SHIFT_TAB_COMBO = KeyCombo(key=KEY_TAB, modifiers=(KEY_LEFTSHIFT,), allow_repeat=False)
ALT_TAB_COMBO = KeyCombo(key=KEY_TAB, modifiers=(KEY_LEFTALT,), allow_repeat=False)
CTRL_U_COMBO = KeyCombo(key=KEY_U, modifiers=(KEY_LEFTCTRL,), allow_repeat=False)

DEFAULT_KEY_MAP: dict[int, KeyMapping] = {
    KEY_UP: KEY_UP,
    KEY_DOWN: KEY_DOWN,
    KEY_LEFT: KEY_LEFT,
    KEY_RIGHT: KEY_RIGHT,
    KEY_SELECT: KEY_ENTER,
    KEY_ENTER: KEY_ENTER,
    KEY_VOLUMEUP: KEY_PAGEUP,
    KEY_VOLUMEDOWN: KEY_PAGEDOWN,
    KEY_ASSISTANT: VOICE_HOTKEY,
    KEY_SEARCH: VOICE_HOTKEY,
    KEY_VOICECOMMAND: VOICE_HOTKEY,
    KEY_MUTE: CTRL_C_COMBO,
    KEY_HOMEPAGE: SHIFT_TAB_COMBO,
    KEY_HOME: SHIFT_TAB_COMBO,
    KEY_MACRO1: ALT_TAB_COMBO,
    KEY_WWW: ALT_TAB_COMBO,
    KEY_PROG1: ALT_TAB_COMBO,
    KEY_MACRO2: CTRL_U_COMBO,
    KEY_MEDIA: CTRL_U_COMBO,
    KEY_PROG2: CTRL_U_COMBO,
}

DEFAULT_LONG_PRESS_THRESHOLD = 0.5
VOICE_KEY_CODES = frozenset({KEY_ASSISTANT, KEY_SEARCH, KEY_VOICECOMMAND})


class KeyMapper:
    """Translates raw remote KeyEvents into virtual keyboard actions."""

    def __init__(
        self,
        sink: VirtualKeyboardSink,
        key_map: Mapping[int, KeyMapping] | None = None,
        long_press_threshold: float = DEFAULT_LONG_PRESS_THRESHOLD,
        on_voice_active: Callable[[bool], None] | None = None,
    ) -> None:
        self._sink = sink
        self._key_map = DEFAULT_KEY_MAP if key_map is None else dict(key_map)
        self._long_press_threshold = long_press_threshold
        self._on_voice_active = on_voice_active
        self._pressed_keys: list[int] = []
        self._back_pressed_at: float | None = None
        self._back_long_triggered = False
        self._voice_active = False

    def handle_event(self, event: KeyEvent) -> None:
        """Process a single KeyEvent and emit mapped virtual key events."""
        if self._on_voice_active is not None and event.code in VOICE_KEY_CODES:
            self._handle_voice_callback(event)
            return

        if event.code == KEY_BACK:
            self._handle_back(event)
            return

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
            if combo.allow_repeat:
                self._sink.write_key(combo.key, KEY_STATE_REPEAT)
                self._sink.syn()
        elif event.value == KEY_STATE_RELEASE:
            self._sink.write_key(combo.key, KEY_STATE_RELEASE)
            self._track_release(combo.key)
            for mod in reversed(combo.modifiers):
                self._sink.write_key(mod, KEY_STATE_RELEASE)
                self._track_release(mod)
            self._sink.syn()

    def tick(self, now: float) -> None:
        """Advance time-based state (e.g. Back button long-press threshold)."""
        if (
            self._back_pressed_at is not None
            and not self._back_long_triggered
            and (now - self._back_pressed_at) >= self._long_press_threshold
        ):
            self._emit_tap(CTRL_C_COMBO)
            self._back_long_triggered = True

    def release_all(self) -> None:
        """Release all currently pressed virtual keys and modifiers in reverse order."""
        self._back_pressed_at = None
        self._back_long_triggered = False
        if self._voice_active and self._on_voice_active is not None:
            self._voice_active = False
            self._on_voice_active(False)
        if not self._pressed_keys:
            return
        for code in reversed(self._pressed_keys):
            self._sink.write_key(code, KEY_STATE_RELEASE)
        self._sink.syn()
        self._pressed_keys.clear()

    def _handle_voice_callback(self, event: KeyEvent) -> None:
        if self._on_voice_active is None:
            return
        if event.value == KEY_STATE_PRESS and not self._voice_active:
            self._voice_active = True
            self._on_voice_active(True)
        elif event.value == KEY_STATE_RELEASE and self._voice_active:
            self._voice_active = False
            self._on_voice_active(False)

    def _track_press(self, code: int) -> None:
        if code not in self._pressed_keys:
            self._pressed_keys.append(code)

    def _track_release(self, code: int) -> None:
        if code in self._pressed_keys:
            self._pressed_keys.remove(code)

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
                self._emit_tap(KeyCombo(key=KEY_ESC))
            self._back_pressed_at = None
            self._back_long_triggered = False

    def _emit_tap(self, combo: KeyCombo) -> None:
        for mod in combo.modifiers:
            self._sink.write_key(mod, KEY_STATE_PRESS)
        self._sink.write_key(combo.key, KEY_STATE_PRESS)
        self._sink.syn()
        self._sink.write_key(combo.key, KEY_STATE_RELEASE)
        for mod in reversed(combo.modifiers):
            self._sink.write_key(mod, KEY_STATE_RELEASE)
        self._sink.syn()
