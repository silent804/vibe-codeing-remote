"""Unified application configuration and ATVVoice environment file management."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from g9n9n_remote.mapper import ACTION_MAP, BUTTON_KEYCODES

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "g9n9n-remote" / "config.json"
DEFAULT_ATVVOICE_ENV_PATH = Path.home() / ".config" / "atvvoice" / "env"

VALID_VOICE_MODES = ("hold_to_talk", "toggle")
VALID_HEX_MODES = ("auto", "cli", "hotkey")
VALID_SKILL_PREFIXES = ("auto", "/", "$", "")
_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
VALID_BUTTONS = frozenset(BUTTON_KEYCODES) | {"back"}
VALID_ACTIONS = frozenset(ACTION_MAP) | {"switch_mic", "none", "voice_skill"}

DEFAULT_BUTTON_MAPPINGS: dict[str, str] = {
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "select": "enter",
    "back": "esc",
    "volume_up": "page_up",
    "volume_down": "page_down",
    "mute": "ctrl_c",
    "home": "shift_tab",
    "youtube": "alt_tab",
    "netflix": "ctrl_u",
    "input": "switch_mic",
}


def is_valid_action(action: str) -> bool:
    """Return True if action is a built-in action, 'open_palette', or non-empty 'macro:<id>'."""
    if not isinstance(action, str):
        return False
    if action in VALID_ACTIONS or action == "open_palette":
        return True
    if action.startswith("macro:"):
        return bool(action[len("macro:") :].strip())
    return False


def _default_button_mappings() -> dict[str, str]:
    return dict(DEFAULT_BUTTON_MAPPINGS)


@dataclass(slots=True)
class CommandMacro:
    """A terminal command macro executable from a remote button or the command palette."""

    id: str
    label: str
    command: str
    prefix: str = "/"
    auto_enter: bool = True
    pinned: bool = False
    aliases: list[str] = field(default_factory=list)
    source: str = "custom"

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("macro id must be a non-empty string")
        self.id = self.id.strip()
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError("macro label must be a non-empty string")
        self.label = self.label.strip()
        if not isinstance(self.command, str) or not self.command.strip():
            raise ValueError("macro command must be a non-empty string")
        if not isinstance(self.prefix, str):
            raise TypeError(f"macro prefix must be a str, got {type(self.prefix).__name__}")
        if not isinstance(self.auto_enter, bool):
            raise TypeError(
                f"macro auto_enter must be a bool, got {type(self.auto_enter).__name__}"
            )
        if not isinstance(self.pinned, bool):
            raise TypeError(f"macro pinned must be a bool, got {type(self.pinned).__name__}")
        if not isinstance(self.aliases, list) or not all(
            isinstance(item, str) for item in self.aliases
        ):
            raise TypeError("macro aliases must be a list of strings")
        self.aliases = [item.strip() for item in self.aliases if item.strip()]
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("macro source must be a non-empty string")
        self.source = self.source.strip()

    def to_dict(self) -> dict[str, Any]:
        """Serialize macro to a plain JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CommandMacro:
        """Construct a CommandMacro from a dictionary."""
        if not isinstance(data, dict):
            raise TypeError(f"macro data must be a dict, got {type(data).__name__}")
        return cls(
            id=data["id"],
            label=data.get("label", data["id"]),
            command=data["command"],
            prefix=data.get("prefix", "/"),
            auto_enter=data.get("auto_enter", True),
            pinned=data.get("pinned", False),
            aliases=list(data.get("aliases", [])),
            source=data.get("source", "custom"),
        )


def _default_macros() -> list[CommandMacro]:
    return [
        CommandMacro(
            id="usage",
            label="Usage",
            command="usage",
            prefix="/",
            auto_enter=True,
            pinned=True,
            aliases=["usage", "use age"],
            source="builtin",
        ),
        CommandMacro(
            id="compact",
            label="Compact",
            command="compact",
            prefix="/",
            auto_enter=True,
            pinned=True,
            aliases=["compact"],
            source="builtin",
        ),
        CommandMacro(
            id="clear",
            label="Clear",
            command="clear",
            prefix="/",
            auto_enter=True,
            pinned=True,
            aliases=["clear"],
            source="builtin",
        ),
    ]


def _require_int(value: Any, name: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _require_float(value: Any, name: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number, got {type(value).__name__}")
    result = float(value)
    if positive and result <= 0.0:
        raise ValueError(f"{name} must be > 0, got {result}")
    return result


@dataclass(slots=True)
class AppConfig:
    """User configuration persisted in config.json."""

    mac: str = ""
    gain_db: int = 0
    frame_timeout_s: int = 0
    keep_alive_s: int = 10
    voice_mode: str = "hold_to_talk"
    auto_reopen: bool = False
    notify_connection: bool = True
    max_recording_s: int = 0
    long_press_threshold_s: float = 0.5
    hex_mode: str = "auto"
    hex_hotkey: str = "Ctrl+Alt+Space"
    skill_prefix: str = "auto"
    button_mappings: dict[str, str] = field(default_factory=_default_button_mappings)
    macros: list[CommandMacro] = field(default_factory=_default_macros)
    recent_macro_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not isinstance(self.mac, str):
            raise TypeError(f"mac must be a str, got {type(self.mac).__name__}")
        self.mac = self.mac.strip()
        if "\n" in self.mac or "\r" in self.mac:
            raise ValueError("mac must not contain newlines")
        if self.mac and not _MAC_RE.match(self.mac):
            raise ValueError(
                f"mac must be empty or a valid colon-separated MAC address, got {self.mac!r}"
            )

        self.gain_db = _require_int(self.gain_db, "gain_db")
        self.frame_timeout_s = _require_int(
            self.frame_timeout_s, "frame_timeout_s", minimum=0
        )
        self.keep_alive_s = _require_int(self.keep_alive_s, "keep_alive_s", minimum=0)
        self.max_recording_s = _require_int(
            self.max_recording_s, "max_recording_s", minimum=0
        )
        self.long_press_threshold_s = _require_float(
            self.long_press_threshold_s, "long_press_threshold_s", positive=True
        )

        if self.voice_mode not in VALID_VOICE_MODES:
            raise ValueError(
                f"voice_mode must be one of {VALID_VOICE_MODES}, got {self.voice_mode!r}"
            )
        if not isinstance(self.auto_reopen, bool):
            raise TypeError(
                f"auto_reopen must be a bool, got {type(self.auto_reopen).__name__}"
            )
        if not isinstance(self.notify_connection, bool):
            raise TypeError(
                f"notify_connection must be a bool, got {type(self.notify_connection).__name__}"
            )
        if self.hex_mode not in VALID_HEX_MODES:
            raise ValueError(
                f"hex_mode must be one of {VALID_HEX_MODES}, got {self.hex_mode!r}"
            )
        if not isinstance(self.hex_hotkey, str) or not self.hex_hotkey.strip():
            raise ValueError("hex_hotkey must be a non-empty string")
        self.hex_hotkey = self.hex_hotkey.strip()
        if self.skill_prefix not in VALID_SKILL_PREFIXES:
            raise ValueError(
                f"skill_prefix must be one of {VALID_SKILL_PREFIXES}, got {self.skill_prefix!r}"
            )

        if not isinstance(self.button_mappings, dict):
            raise TypeError("button_mappings must be a dict")
        merged = _default_button_mappings()
        for key, action in self.button_mappings.items():
            if not isinstance(key, str) or not isinstance(action, str):
                raise TypeError("button_mappings keys and values must be strings")
            if key not in VALID_BUTTONS:
                raise ValueError(f"Unknown button {key!r} in button_mappings")
            if not is_valid_action(action):
                raise ValueError(f"Unknown action {action!r} for button {key!r}")
            merged[key] = action
        self.button_mappings = merged

        if not isinstance(self.macros, list):
            raise TypeError("macros must be a list")
        normalized_macros: list[CommandMacro] = []
        for item in self.macros:
            if isinstance(item, CommandMacro):
                normalized_macros.append(item)
            elif isinstance(item, dict):
                normalized_macros.append(CommandMacro.from_dict(item))
            else:
                raise TypeError(
                    f"macros entries must be CommandMacro or dict, got {type(item).__name__}"
                )
        self.macros = normalized_macros

        if not isinstance(self.recent_macro_ids, list) or not all(
            isinstance(item, str) and item.strip() for item in self.recent_macro_ids
        ):
            raise TypeError("recent_macro_ids must be a list of non-empty strings")
        self.recent_macro_ids = [item.strip() for item in self.recent_macro_ids]

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a plain JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        """Create an AppConfig from a partial or full dictionary, filling defaults."""
        if not isinstance(data, dict):
            raise TypeError(f"config data must be a dict, got {type(data).__name__}")
        defaults = cls()
        return cls(
            mac=data.get("mac", defaults.mac),
            gain_db=data.get("gain_db", defaults.gain_db),
            frame_timeout_s=data.get("frame_timeout_s", defaults.frame_timeout_s),
            keep_alive_s=data.get("keep_alive_s", defaults.keep_alive_s),
            voice_mode=data.get("voice_mode", defaults.voice_mode),
            auto_reopen=data.get("auto_reopen", defaults.auto_reopen),
            notify_connection=data.get("notify_connection", defaults.notify_connection),
            max_recording_s=data.get("max_recording_s", defaults.max_recording_s),
            long_press_threshold_s=data.get(
                "long_press_threshold_s", defaults.long_press_threshold_s
            ),
            hex_mode=data.get("hex_mode", defaults.hex_mode),
            hex_hotkey=data.get("hex_hotkey", defaults.hex_hotkey),
            skill_prefix=data.get("skill_prefix", defaults.skill_prefix),
            button_mappings=data.get("button_mappings", defaults.button_mappings),
            macros=(
                defaults.macros
                if data.get("macros") is None
                else data["macros"]
            ),
            recent_macro_ids=(
                defaults.recent_macro_ids
                if data.get("recent_macro_ids") is None
                else data["recent_macro_ids"]
            ),
        )


def load_config(path: Path | str | None = None) -> AppConfig:
    """Load AppConfig from JSON file, returning defaults if the file does not exist."""
    target = Path(path).expanduser() if path is not None else DEFAULT_CONFIG_PATH
    if not target.exists():
        return AppConfig()
    raw_text = target.read_text(encoding="utf-8")
    data = json.loads(raw_text)
    return AppConfig.from_dict(data)


def _atomic_write_text(target: Path, content: str) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            delete=False,
        ) as handle:
            tmp_path = handle.name
            handle.write(content)
            handle.flush()
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise
    return target


def save_config(config: AppConfig, path: Path | str | None = None) -> Path:
    """Persist AppConfig as formatted JSON and return the written path."""
    target = Path(path).expanduser() if path is not None else DEFAULT_CONFIG_PATH
    content = json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n"
    return _atomic_write_text(target, content)


def write_atvvoice_env(config: AppConfig, path: Path | str | None = None) -> Path:
    """Write systemd EnvironmentFile for atvvoice.service and return the written path."""
    target = Path(path).expanduser() if path is not None else DEFAULT_ATVVOICE_ENV_PATH

    args: list[str] = []
    if config.mac:
        args.extend(["--device", config.mac])
    args.extend(
        [
            "--frame-timeout",
            str(config.frame_timeout_s),
            "--gain",
            str(config.gain_db),
            "--keep-alive",
            str(config.keep_alive_s),
        ]
    )

    lines = [
        "# Generated by g9n9n-remote",
        f"G9N9N_MAC={config.mac}",
        f"G9N9N_GAIN={config.gain_db}",
        f"G9N9N_FRAME_TIMEOUT={config.frame_timeout_s}",
        f"G9N9N_KEEP_ALIVE={config.keep_alive_s}",
        f"ATVVOICE_ARGS={' '.join(args)}",
    ]
    return _atomic_write_text(target, "\n".join(lines) + "\n")
