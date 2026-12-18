"""Pure key mapping state machine."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from g9n9n_remote.events import KeyEvent, VirtualKeyboardSink
from g9n9n_remote.keycodes import (
    KEY_ASSISTANT,
    KEY_BACK,
    KEY_C,
    KEY_CAMERA_ACCESS_DISABLE,
    KEY_CAMERA_ACCESS_TOGGLE,
    KEY_DOWN,
    KEY_ENTER,
    KEY_ESC,
    KEY_HOME,
    KEY_HOMEPAGE,
    KEY_LEFT,
    KEY_LEFTALT,
    KEY_LEFTCTRL,
    KEY_LEFTMETA,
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
    KEY_TV,
    KEY_U,
    KEY_UP,
    KEY_V,
    KEY_VOICECOMMAND,
    KEY_VOLUMEDOWN,
    KEY_VOLUMEUP,
    KEY_WWW,
)

if TYPE_CHECKING:
    from g9n9n_remote.config import AppConfig
    from g9n9n_remote.palette import PaletteController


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
    KEY_CAMERA_ACCESS_DISABLE: ALT_TAB_COMBO,
    KEY_MACRO2: CTRL_U_COMBO,
    KEY_MEDIA: CTRL_U_COMBO,
    KEY_PROG2: CTRL_U_COMBO,
    KEY_CAMERA_ACCESS_TOGGLE: CTRL_U_COMBO,
}

DEFAULT_LONG_PRESS_THRESHOLD = 0.5
_PALETTE_REPEAT_DELAY = 0.45
_PALETTE_REPEAT_INTERVAL = 0.20
VOICE_KEY_CODES = frozenset({KEY_ASSISTANT, KEY_SEARCH, KEY_VOICECOMMAND})
PALETTE_NAV_CODES = frozenset(
    {KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_SELECT, KEY_ENTER, KEY_BACK}
)

ACTION_MAP: dict[str, KeyMapping] = {
    "up": KEY_UP,
    "down": KEY_DOWN,
    "left": KEY_LEFT,
    "right": KEY_RIGHT,
    "enter": KEY_ENTER,
    "esc": KEY_ESC,
    "page_up": KEY_PAGEUP,
    "page_down": KEY_PAGEDOWN,
    "ctrl_c": CTRL_C_COMBO,
    "shift_tab": SHIFT_TAB_COMBO,
    "alt_tab": ALT_TAB_COMBO,
    "ctrl_u": CTRL_U_COMBO,
    "space": KEY_SPACE,
    "tab": KEY_TAB,
}

BUTTON_KEYCODES: dict[str, tuple[int, ...]] = {
    "up": (KEY_UP,),
    "down": (KEY_DOWN,),
    "left": (KEY_LEFT,),
    "right": (KEY_RIGHT,),
    "select": (KEY_SELECT, KEY_ENTER),
    "volume_up": (KEY_VOLUMEUP,),
    "volume_down": (KEY_VOLUMEDOWN,),
    "mute": (KEY_MUTE,),
    "home": (KEY_HOMEPAGE, KEY_HOME),
    "youtube": (KEY_MACRO1, KEY_WWW, KEY_PROG1, KEY_CAMERA_ACCESS_DISABLE),
    "netflix": (KEY_MACRO2, KEY_MEDIA, KEY_PROG2, KEY_CAMERA_ACCESS_TOGGLE),
    "input": (KEY_TV,),
}

_HOTKEY_MODIFIERS: dict[str, int] = {
    "ctrl": KEY_LEFTCTRL,
    "control": KEY_LEFTCTRL,
    "alt": KEY_LEFTALT,
    "shift": KEY_LEFTSHIFT,
    "super": KEY_LEFTMETA,
    "meta": KEY_LEFTMETA,
    "win": KEY_LEFTMETA,
}

_HOTKEY_KEYS: dict[str, int] = {
    "space": KEY_SPACE,
    "tab": KEY_TAB,
    "enter": KEY_ENTER,
    "return": KEY_ENTER,
    "esc": KEY_ESC,
    "escape": KEY_ESC,
    "up": KEY_UP,
    "down": KEY_DOWN,
    "left": KEY_LEFT,
    "right": KEY_RIGHT,
    "page_up": KEY_PAGEUP,
    "pageup": KEY_PAGEUP,
    "page_down": KEY_PAGEDOWN,
    "pagedown": KEY_PAGEDOWN,
    "a": 30,
    "b": 48,
    "c": KEY_C,
    "d": 32,
    "e": 18,
    "f": 33,
    "g": 34,
    "h": 35,
    "i": 23,
    "j": 36,
    "k": 37,
    "l": 38,
    "m": 50,
    "n": 49,
    "o": 24,
    "p": 25,
    "q": 16,
    "r": 19,
    "s": 31,
    "t": 20,
    "u": KEY_U,
    "v": KEY_V,
    "w": 17,
    "x": 45,
    "y": 21,
    "z": 44,
    **{f"f{i}": 58 + i for i in range(1, 11)},
    "f11": 87,
    "f12": 88,
}


def parse_hotkey(hotkey: str) -> KeyCombo:
    """Parse a human-readable hotkey string like 'Ctrl+Alt+Space' into a KeyCombo."""
    if not isinstance(hotkey, str) or not hotkey.strip():
        raise ValueError("hotkey must be a non-empty string")
    parts = [part.strip().lower() for part in hotkey.split("+")]
    if any(not part for part in parts):
        raise ValueError(f"Invalid hotkey syntax: {hotkey!r}")

    modifiers: list[int] = []
    main_key: int | None = None
    for part in parts:
        if part in _HOTKEY_MODIFIERS:
            mod = _HOTKEY_MODIFIERS[part]
            if mod not in modifiers:
                modifiers.append(mod)
        elif part in _HOTKEY_KEYS:
            if main_key is not None:
                raise ValueError(f"Hotkey must have exactly one non-modifier key: {hotkey!r}")
            main_key = _HOTKEY_KEYS[part]
        else:
            raise ValueError(f"Unsupported key {part!r} in hotkey {hotkey!r}")

    if main_key is None:
        raise ValueError(f"Hotkey must specify a non-modifier key: {hotkey!r}")
    return KeyCombo(key=main_key, modifiers=tuple(modifiers))


class KeyMapper:
    """Translates raw remote KeyEvents into virtual keyboard actions."""

    def __init__(
        self,
        sink: VirtualKeyboardSink,
        key_map: Mapping[int, KeyMapping] | None = None,
        long_press_threshold: float = DEFAULT_LONG_PRESS_THRESHOLD,
        on_voice_active: Callable[[bool], None] | None = None,
        on_switch_mic: Callable[[], None] | None = None,
        switch_mic_codes: Iterable[int] = (),
        back_short_action: KeyCombo | None = None,
        on_tick: Callable[[float], None] | None = None,
        on_macro: Callable[[str], None] | None = None,
        macro_codes: Mapping[int, str] | None = None,
        palette: PaletteController | None = None,
        palette_codes: Iterable[int] = (),
        on_voice_skill: Callable[[bool], None] | None = None,
        voice_skill_codes: Iterable[int] = (),
    ) -> None:
        self._sink = sink
        self._key_map = dict(DEFAULT_KEY_MAP) if key_map is None else dict(key_map)
        self._long_press_threshold = long_press_threshold
        self._on_voice_active = on_voice_active
        self._on_switch_mic = on_switch_mic
        self._switch_mic_codes = frozenset(switch_mic_codes)
        self._back_short_action = back_short_action or KeyCombo(key=KEY_ESC)
        self._on_tick = on_tick
        self._on_macro = on_macro
        self._macro_codes = dict(macro_codes) if macro_codes is not None else {}
        self._palette = palette
        self._palette_codes = frozenset(palette_codes)
        self._on_voice_skill = on_voice_skill
        self._voice_skill_codes = frozenset(voice_skill_codes)
        self._voice_skill_active = False
        self._palette_intercepted_codes: set[int] = set()
        self._palette_repeat_code: int | None = None
        self._palette_repeat_started_at: float | None = None
        self._palette_last_repeat_at: float | None = None
        self._pressed_keys: list[int] = []
        self._back_pressed_at: float | None = None
        self._back_long_triggered = False
        self._voice_active = False

    @classmethod
    def from_config(
        cls,
        sink: VirtualKeyboardSink,
        config: AppConfig,
        *,
        on_voice_active: Callable[[bool], None] | None = None,
        on_switch_mic: Callable[[], None] | None = None,
        on_tick: Callable[[float], None] | None = None,
        on_macro: Callable[[str], None] | None = None,
        palette: PaletteController | None = None,
        on_voice_skill: Callable[[bool], None] | None = None,
    ) -> KeyMapper:
        """Build a KeyMapper configured from an AppConfig instance."""
        key_map: dict[int, KeyMapping] = dict(DEFAULT_KEY_MAP)
        voice_hotkey = parse_hotkey(config.hex_hotkey)
        for voice_code in VOICE_KEY_CODES:
            key_map[voice_code] = voice_hotkey
        switch_mic_codes: set[int] = set()
        macro_codes: dict[int, str] = {}
        palette_codes: set[int] = set()
        voice_skill_codes: set[int] = set()

        for button, action in config.button_mappings.items():
            codes = BUTTON_KEYCODES.get(button)
            if codes is None:
                continue
            if action == "switch_mic":
                for code in codes:
                    key_map.pop(code, None)
                    switch_mic_codes.add(code)
            elif action == "open_palette":
                for code in codes:
                    key_map.pop(code, None)
                    palette_codes.add(code)
            elif action == "voice_skill":
                for code in codes:
                    key_map.pop(code, None)
                    voice_skill_codes.add(code)
            elif action.startswith("macro:"):
                macro_id = action[len("macro:") :].strip()
                if macro_id:
                    for code in codes:
                        key_map.pop(code, None)
                        macro_codes[code] = macro_id
            elif action in ("none", ""):
                for code in codes:
                    key_map.pop(code, None)
            elif action in ACTION_MAP:
                target = ACTION_MAP[action]
                for code in codes:
                    key_map[code] = target

        back_action_name = config.button_mappings.get("back", "esc")
        back_target = ACTION_MAP.get(back_action_name, KEY_ESC)
        back_short = (
            back_target
            if isinstance(back_target, KeyCombo)
            else KeyCombo(key=back_target)
        )

        return cls(
            sink=sink,
            key_map=key_map,
            long_press_threshold=config.long_press_threshold_s,
            on_voice_active=on_voice_active,
            on_switch_mic=on_switch_mic,
            switch_mic_codes=switch_mic_codes,
            back_short_action=back_short,
            on_tick=on_tick,
            on_macro=on_macro,
            macro_codes=macro_codes,
            palette=palette,
            palette_codes=palette_codes,
            on_voice_skill=on_voice_skill,
            voice_skill_codes=voice_skill_codes,
        )

    def handle_event(self, event: KeyEvent) -> None:
        """Process a single KeyEvent and emit mapped virtual key events."""
        if self._on_voice_active is not None and event.code in VOICE_KEY_CODES:
            if (
                event.value == KEY_STATE_PRESS
                and self._palette is not None
                and self._palette.is_open
            ):
                self._palette.enable_voice_capture()
            self._handle_voice_callback(event)
            return

        if event.code in self._palette_codes:
            if event.value == KEY_STATE_PRESS and self._palette is not None:
                self._palette.toggle()
            return

        if self._palette is not None and self._palette.is_open and event.code in PALETTE_NAV_CODES:
            self._handle_palette_nav(event)
            return

        if event.code in self._palette_intercepted_codes:
            if event.value == KEY_STATE_RELEASE:
                self._palette_intercepted_codes.discard(event.code)
                return
            if event.value == KEY_STATE_REPEAT:
                return

        if event.code in self._voice_skill_codes:
            if self._on_voice_skill is not None:
                if event.value == KEY_STATE_PRESS and not self._voice_skill_active:
                    self._voice_skill_active = True
                    self._on_voice_skill(True)
                elif event.value == KEY_STATE_RELEASE and self._voice_skill_active:
                    self._voice_skill_active = False
                    self._on_voice_skill(False)
            return

        if event.code in self._switch_mic_codes:
            if event.value == KEY_STATE_PRESS and self._on_switch_mic is not None:
                self._on_switch_mic()
            return

        if event.code in self._macro_codes:
            if event.value == KEY_STATE_PRESS and self._on_macro is not None:
                self._on_macro(self._macro_codes[event.code])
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
        if self._palette is not None:
            self._palette.sync_from_disk()
            if (
                self._palette.is_open
                and self._palette_repeat_code in (KEY_UP, KEY_DOWN)
                and self._palette_repeat_started_at is not None
                and self._palette_last_repeat_at is not None
                and (now - self._palette_repeat_started_at) >= _PALETTE_REPEAT_DELAY
                and (now - self._palette_last_repeat_at) >= _PALETTE_REPEAT_INTERVAL
            ):
                if self._palette_repeat_code == KEY_UP:
                    self._palette.move_up()
                else:
                    self._palette.move_down()
                self._palette_last_repeat_at = now
            elif not self._palette.is_open:
                self._clear_palette_repeat()
        if (
            self._back_pressed_at is not None
            and not self._back_long_triggered
            and (now - self._back_pressed_at) >= self._long_press_threshold
        ):
            self._emit_tap(CTRL_C_COMBO)
            self._back_long_triggered = True
        if self._on_tick is not None:
            self._on_tick(now)

    def _clear_palette_repeat(self) -> None:
        self._palette_repeat_code = None
        self._palette_repeat_started_at = None
        self._palette_last_repeat_at = None

    def release_all(self) -> None:
        """Release all currently pressed virtual keys and modifiers in reverse order."""
        self._back_pressed_at = None
        self._back_long_triggered = False
        self._palette_intercepted_codes.clear()
        self._clear_palette_repeat()
        if self._palette is not None and self._palette.is_open:
            self._palette.close()
        if self._voice_active and self._on_voice_active is not None:
            self._voice_active = False
            self._on_voice_active(False)
        if not self._pressed_keys:
            return
        for code in reversed(self._pressed_keys):
            self._sink.write_key(code, KEY_STATE_RELEASE)
        self._sink.syn()
        self._pressed_keys.clear()

    def _handle_palette_nav(self, event: KeyEvent) -> None:
        assert self._palette is not None
        if event.value == KEY_STATE_RELEASE:
            self._palette_intercepted_codes.discard(event.code)
            if event.code == self._palette_repeat_code:
                self._clear_palette_repeat()
            return
        if event.value == KEY_STATE_REPEAT:
            if event.code == KEY_UP:
                self._palette.move_up()
            elif event.code == KEY_DOWN:
                self._palette.move_down()
            return
        if event.value != KEY_STATE_PRESS:
            return
        self._palette_intercepted_codes.add(event.code)
        if event.code == KEY_UP:
            self._palette.move_up()
            self._palette_repeat_code = KEY_UP
            self._palette_repeat_started_at = event.timestamp
            self._palette_last_repeat_at = event.timestamp
        elif event.code == KEY_DOWN:
            self._palette.move_down()
            self._palette_repeat_code = KEY_DOWN
            self._palette_repeat_started_at = event.timestamp
            self._palette_last_repeat_at = event.timestamp
        elif event.code == KEY_LEFT:
            self._palette.prev_tab()
        elif event.code == KEY_RIGHT:
            self._palette.next_tab()
        elif event.code in (KEY_SELECT, KEY_ENTER):
            self._clear_palette_repeat()
            self._palette.confirm()
        elif event.code == KEY_BACK:
            self._clear_palette_repeat()
            self._palette.close()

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
                self._emit_tap(self._back_short_action)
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
