"""Backend service layer for the Control Center Web UI and Tray."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
import os
from pathlib import Path
import threading
from typing import Any

from g9n9n_remote.config import (
    DEFAULT_ATVVOICE_ENV_PATH,
    DEFAULT_CONFIG_PATH,
    AppConfig,
    CommandMacro,
    load_config,
    save_config,
    write_atvvoice_env,
)
from g9n9n_remote.discovery import InputDeviceInfo, find_g9n9n_devices
from g9n9n_remote.evdev_adapter import EvdevUInputSink, list_evdev_devices
from g9n9n_remote.hex_vocab import find_hex_binary, sync_hex_vocabulary
from g9n9n_remote.macro_runner import CommandMacroRunner
from g9n9n_remote.mapper import ACTION_MAP, BUTTON_KEYCODES
from g9n9n_remote.mic_switcher import (
    MicSwitcherError,
    list_pipewire_sources,
    set_default_source,
    toggle_microphone,
)
from g9n9n_remote.palette import PaletteController
from g9n9n_remote.skill_discovery import (
    DiscoveredCommand,
    discover_commands,
    filter_commands,
    serialize_command,
)
from g9n9n_remote.system import CommandRunner, find_binary

MANAGED_SERVICES: tuple[str, ...] = ("atvvoice.service", "g9n9n-remote.service")


def _validate_service(service: str) -> str:
    if service not in MANAGED_SERVICES:
        allowed = ", ".join(MANAGED_SERVICES)
        raise ValueError(f"Unsupported service {service!r}; expected one of: {allowed}")
    return service


class _LazyUInputSink:
    """Lazily open EvdevUInputSink only when keystrokes are actually emitted."""

    def __init__(self) -> None:
        self._sink: EvdevUInputSink | None = None

    def _get(self) -> EvdevUInputSink:
        if self._sink is None:
            self._sink = EvdevUInputSink()
        return self._sink

    def write_key(self, code: int, value: int) -> None:
        self._get().write_key(code, value)

    def syn(self) -> None:
        self._get().syn()

    def close(self) -> None:
        if self._sink is not None:
            self._sink.close()
            self._sink = None


class ControlBackend:
    """Coordinates status checks, config persistence, mic switching, and systemd actions."""

    def __init__(
        self,
        runner: CommandRunner,
        config_path: Path = DEFAULT_CONFIG_PATH,
        env_path: Path = DEFAULT_ATVVOICE_ENV_PATH,
        *,
        device_lister: Callable[[], list[InputDeviceInfo]] | None = None,
        hex_finder: Callable[[], str | None] | None = None,
        atvvoice_finder: Callable[[], str | None] | None = None,
        uinput_path: str = "/dev/uinput",
        palette: PaletteController | None = None,
        palette_state_path: Path | None = None,
        macro_runner: CommandMacroRunner | None = None,
        skill_discoverer: Callable[[], list[DiscoveredCommand]] | None = None,
    ) -> None:
        self.runner = runner
        self.config_path = Path(config_path)
        self.env_path = Path(env_path)
        self._device_lister = device_lister or list_evdev_devices
        self._hex_finder = hex_finder or find_hex_binary
        self._atvvoice_finder = atvvoice_finder or (lambda: find_binary("atvvoice"))
        self._uinput_path = uinput_path
        self._palette = palette
        self._palette_state_path = (
            Path(palette_state_path)
            if palette_state_path is not None
            else self.config_path.parent / "palette_state.json"
        )
        self._macro_runner = macro_runner
        self._skill_discoverer = skill_discoverer or discover_commands
        self._config_lock = threading.Lock()

    def get_status(self) -> dict[str, Any]:
        """Return PipeWire sources, systemd service states, and hardware diagnostics."""
        sources: list[dict[str, Any]] = []
        sources_error: str | None = None
        try:
            sources = [asdict(src) for src in list_pipewire_sources(self.runner)]
        except MicSwitcherError as exc:
            sources_error = str(exc)

        services: dict[str, str] = {}
        for service in MANAGED_SERVICES:
            result = self.runner.run(["systemctl", "--user", "is-active", service])
            state = result.stdout.strip()
            if not state:
                state = "active" if result.ok else "unknown"
            services[service] = state

        hex_installed = bool(self._hex_finder())
        atvvoice_installed = bool(self._atvvoice_finder())
        uinput_writable = os.access(self._uinput_path, os.W_OK)

        g9n9n_connected = False
        try:
            g9n9n_connected = bool(find_g9n9n_devices(self._device_lister()))
        except Exception:
            g9n9n_connected = False

        status: dict[str, Any] = {
            "sources": sources,
            "services": services,
            "hex_installed": hex_installed,
            "atvvoice_installed": atvvoice_installed,
            "uinput_writable": uinput_writable,
            "g9n9n_connected": g9n9n_connected,
        }
        if sources_error is not None:
            status["sources_error"] = sources_error
        return status

    def get_config(self) -> dict[str, Any]:
        """Load AppConfig and include available button and action choices for the UI."""
        config = load_config(self.config_path)
        data = asdict(config)
        macro_actions = [f"macro:{macro.id}" for macro in config.macros]
        data["available_actions"] = sorted(
            {
                *ACTION_MAP.keys(),
                "switch_mic",
                "none",
                "open_palette",
                "voice_skill",
                *macro_actions,
            }
        )
        data["available_buttons"] = sorted([*BUTTON_KEYCODES.keys(), "back"])
        return data

    def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist AppConfig, sync ATVVoice env, and restart services."""
        if not isinstance(payload, dict):
            raise TypeError(f"payload must be a dict, got {type(payload).__name__}")

        with self._config_lock:
            current = load_config(self.config_path).to_dict()
            merged = {**current, **payload}
            config = AppConfig.from_dict(merged)

            save_config(config, self.config_path)
            write_atvvoice_env(config, self.env_path)
            if self._palette is not None:
                self._palette.update_config(config)

        restarted: dict[str, bool] = {}
        for service in MANAGED_SERVICES:
            res = self.runner.run(["systemctl", "--user", "restart", service])
            restarted[service] = res.ok

        return {
            "ok": all(restarted.values()),
            "config": config.to_dict(),
            "restarted": restarted,
        }

    def switch_mic(self, node_id: int | None = None) -> dict[str, Any]:
        """Toggle between remote/PC mic when node_id is None, or select node_id."""
        if node_id is None:
            updated = toggle_microphone(self.runner, notify=True)
            return {"ok": True, "active": asdict(updated)}

        if isinstance(node_id, bool) or not isinstance(node_id, int):
            raise TypeError(f"node_id must be an int, got {type(node_id).__name__}")
        set_default_source(self.runner, node_id)
        self.runner.run(["notify-send", "G9N9N Mic Switcher", f"Active mic: node {node_id}"])
        return {"ok": True, "node_id": node_id}

    def restart_service(self, service: str) -> dict[str, Any]:
        """Restart one of the managed systemd user services."""
        _validate_service(service)
        result = self.runner.run(["systemctl", "--user", "restart", service])
        return {
            "ok": result.ok,
            "service": service,
            "returncode": result.returncode,
            "stderr": result.stderr.strip(),
        }

    def get_logs(self, service: str, lines: int = 50) -> dict[str, Any]:
        """Fetch recent journalctl user logs for a managed service."""
        _validate_service(service)
        if isinstance(lines, bool) or not isinstance(lines, int):
            raise TypeError(f"lines must be an int, got {type(lines).__name__}")
        if lines <= 0:
            raise ValueError(f"lines must be > 0, got {lines}")
        clamped_lines = min(lines, 500)

        result = self.runner.run(
            [
                "journalctl",
                "--user",
                "-u",
                service,
                "-n",
                str(clamped_lines),
                "--no-pager",
                "-o",
                "short-iso",
            ]
        )
        return {
            "ok": result.ok,
            "service": service,
            "lines": clamped_lines,
            "logs": result.stdout,
            "stderr": result.stderr.strip(),
        }

    def _persist_mru(self, recent_ids: list[str]) -> None:
        with self._config_lock:
            cfg = load_config(self.config_path)
            cfg.recent_macro_ids = list(recent_ids)
            save_config(cfg, self.config_path)

    def _restart_remote_daemon(self) -> bool:
        try:
            res = self.runner.run(["systemctl", "--user", "restart", "g9n9n-remote.service"])
            return res.ok
        except Exception:
            return False

    def _get_palette_controller(self) -> PaletteController:
        if self._palette is None:
            with self._config_lock:
                if self._palette is None:
                    runner = self._macro_runner
                    if runner is None:
                        runner = CommandMacroRunner(
                            runner=self.runner,
                            sink=_LazyUInputSink(),
                        )
                    self._palette = PaletteController(
                        config=load_config(self.config_path),
                        macro_runner=runner,
                        discovered_commands=self._skill_discoverer(),
                        on_mru_update=self._persist_mru,
                        state_path=self._palette_state_path,
                    )
        return self._palette

    def list_skills(self, query: str = "") -> dict[str, Any]:
        """Discover local AI CLI skills and built-in commands, optionally filtered by query."""
        if not isinstance(query, str):
            raise TypeError(f"query must be a str, got {type(query).__name__}")
        commands = self._skill_discoverer()
        matched = filter_commands(commands, query)
        return {
            "skills": [serialize_command(cmd) for cmd in matched],
            "query": query,
            "total": len(matched),
        }

    def refresh_skills(self, query: str = "") -> dict[str, Any]:
        """Re-scan installed AI CLI skills, refresh PaletteController, and restart daemon."""
        if not isinstance(query, str):
            raise TypeError(f"query must be a str, got {type(query).__name__}")
        commands = self._skill_discoverer()
        if self._palette is not None:
            self._palette.refresh_discovered(commands)
        restarted = self._restart_remote_daemon()
        matched = filter_commands(commands, query)
        return {
            "ok": True,
            "skills": [serialize_command(cmd) for cmd in matched],
            "query": query,
            "total": len(matched),
            "restarted": restarted,
        }

    def get_macros(self) -> dict[str, Any]:
        """Return configured CommandMacros and MRU macro IDs."""
        config = load_config(self.config_path)
        return {
            "macros": [macro.to_dict() for macro in config.macros],
            "recent_macro_ids": list(config.recent_macro_ids),
        }

    def upsert_macro(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create or update a CommandMacro, persist config.json, and sync PaletteController."""
        if not isinstance(payload, dict):
            raise TypeError(f"payload must be a dict, got {type(payload).__name__}")
        raw_id = payload.get("id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise ValueError("macro id must be a non-empty string")
        target_id = raw_id.strip()

        with self._config_lock:
            config = load_config(self.config_path)
            existing_idx = next(
                (idx for idx, item in enumerate(config.macros) if item.id == target_id),
                None,
            )
            if existing_idx is not None:
                merged_payload = {**config.macros[existing_idx].to_dict(), **payload}
                macro = CommandMacro.from_dict(merged_payload)
                config.macros[existing_idx] = macro
            else:
                macro = CommandMacro.from_dict(payload)
                config.macros.append(macro)

            save_config(config, self.config_path)
            if self._palette is not None:
                self._palette.update_config(config)

        restarted = self._restart_remote_daemon()
        return {
            "ok": True,
            "macro": macro.to_dict(),
            "macros": [item.to_dict() for item in config.macros],
            "restarted": {"g9n9n-remote.service": restarted},
        }

    def delete_macro(self, macro_id: str) -> dict[str, Any]:
        """Delete a CommandMacro by ID, persist config.json, and sync PaletteController."""
        if not isinstance(macro_id, str) or not macro_id.strip():
            raise ValueError("macro_id must be a non-empty string")
        target_id = macro_id.strip()

        with self._config_lock:
            config = load_config(self.config_path)
            remaining = [item for item in config.macros if item.id != target_id]
            if len(remaining) == len(config.macros):
                raise ValueError(f"Macro not found: {target_id!r}")
            config.macros = remaining
            config.recent_macro_ids = [mid for mid in config.recent_macro_ids if mid != target_id]
            save_config(config, self.config_path)
            if self._palette is not None:
                self._palette.update_config(config)

        restarted = self._restart_remote_daemon()
        return {
            "ok": True,
            "deleted_id": target_id,
            "macros": [item.to_dict() for item in config.macros],
            "restarted": {"g9n9n-remote.service": restarted},
        }

    def sync_hex_vocabulary(self) -> dict[str, Any]:
        """Sync pinned/custom macros and voice aliases to Hex vocabulary."""
        config = load_config(self.config_path)
        hex_bin = self._hex_finder() or "hex"
        result = sync_hex_vocabulary(
            config.macros,
            runner=self.runner,
            hex_bin=hex_bin,
        )
        return {
            "ok": len(result.errors) == 0,
            "added": list(result.added),
            "skipped": list(result.skipped),
            "errors": list(result.errors),
            "total_candidates": result.total_candidates,
            "hex_bin": hex_bin,
        }

    def get_palette(self) -> dict[str, Any]:
        """Return the current Quick Command Palette state snapshot."""
        palette = self._get_palette_controller()
        palette.sync_from_disk()
        return palette.snapshot()

    def palette_action(
        self,
        action: str,
        query: str | None = None,
        tab: str | None = None,
    ) -> dict[str, Any]:
        """Execute a Quick Command Palette navigation or confirmation action."""
        palette = self._get_palette_controller()
        palette.sync_from_disk()
        if action == "open":
            palette.open()
            if tab is not None:
                palette.set_tab(tab)
        elif action == "close":
            palette.close()
        elif action == "toggle":
            palette.toggle()
        elif action == "next_tab":
            palette.next_tab()
        elif action == "prev_tab":
            palette.prev_tab()
        elif action == "set_tab":
            if not isinstance(tab, str) or not tab.strip():
                raise ValueError("Missing or invalid 'tab' field")
            palette.set_tab(tab.strip())
        elif action == "move_up":
            palette.move_up()
        elif action == "move_down":
            palette.move_down()
        elif action == "set_query":
            palette.set_query("" if query is None else query)
        elif action == "confirm":
            palette.confirm()
        else:
            raise ValueError(f"Unsupported palette action {action!r}")
        return palette.snapshot()
