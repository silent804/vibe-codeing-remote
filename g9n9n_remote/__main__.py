"""CLI entrypoint for the G9N9N Key Mapper Daemon."""

from collections.abc import Callable
import logging
import os
import shutil
import signal
import subprocess
import threading

from g9n9n_remote.atvvoice_dbus import reopen_atvvoice_mic, watch_atvvoice_mic
from g9n9n_remote.config import DEFAULT_CONFIG_PATH, AppConfig, load_config, save_config
from g9n9n_remote.daemon import run_daemon
from g9n9n_remote.evdev_adapter import (
    EvdevInputSource,
    EvdevUInputSink,
    list_evdev_devices,
)
from g9n9n_remote.macro_runner import CommandMacroRunner
from g9n9n_remote.mapper import KeyMapper
from g9n9n_remote.mic_switcher import toggle_microphone
from g9n9n_remote.palette import PaletteController
from g9n9n_remote.system import CommandRunner, SubprocessCommandRunner
from g9n9n_remote.voice_controller import VoiceController

_LOGGER = logging.getLogger(__name__)


def find_hex_binary() -> str | None:
    """Locate the Hex CLI binary if installed on this machine."""
    which_hex = shutil.which("hex")
    if which_hex:
        return which_hex
    local_hex = os.path.expanduser("~/.local/bin/hex")
    if os.path.isfile(local_hex) and os.access(local_hex, os.X_OK):
        return local_hex
    return None


def make_hex_voice_handler(
    hex_bin: str,
    runner: CommandRunner | None = None,
    *,
    print_mode_fn: Callable[[], bool] | None = None,
    on_transcript: Callable[[str], None] | None = None,
) -> Callable[[bool], None]:
    """Return a callback that starts/stops Hex dictation directly via CLI."""
    active_runner = runner if runner is not None else SubprocessCommandRunner()

    def _stop_and_print() -> None:
        result = active_runner.run([hex_bin, "dictation", "stop", "--print"], timeout=15.0)
        transcript = result.stdout.strip().strip(" \t\r\n.,?!。，、;:\"'`")
        if result.ok and transcript and on_transcript is not None:
            on_transcript(transcript)
        elif not result.ok and result.returncode != 4:
            _LOGGER.warning(
                "Hex dictation stop --print failed (rc=%s): %s",
                result.returncode,
                result.stderr.strip(),
            )

    def _on_voice_active(active: bool) -> None:
        if not active and print_mode_fn is not None and print_mode_fn():
            threading.Thread(target=_stop_and_print, daemon=True).start()
            return
        action = "start" if active else "stop"
        try:
            subprocess.Popen(
                [hex_bin, "dictation", action],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            _LOGGER.warning("Failed to invoke %s dictation %s: %s", hex_bin, action, exc)

    return _on_voice_active


def make_switch_mic_handler(runner: CommandRunner | None = None) -> Callable[[], None]:
    """Return a non-blocking callback that toggles the active PipeWire microphone."""
    active_runner = runner if runner is not None else SubprocessCommandRunner()

    def _run_toggle() -> None:
        try:
            target = toggle_microphone(active_runner, notify=True)
            _LOGGER.info("Switched default microphone to %s (node %d)", target.name, target.node_id)
        except Exception as exc:
            _LOGGER.warning("Failed to switch microphone: %s", exc)

    def _on_switch_mic() -> None:
        threading.Thread(target=_run_toggle, daemon=True).start()

    return _on_switch_mic


def make_macro_handler(
    config: AppConfig,
    macro_runner: CommandMacroRunner,
) -> Callable[[str], None]:
    """Return a serialized non-blocking callback that executes a configured CommandMacro."""
    macros_by_id = {macro.id: macro for macro in config.macros}
    lock = threading.Lock()

    def _run_macro(macro_id: str) -> None:
        macro = macros_by_id.get(macro_id)
        if macro is None:
            _LOGGER.warning("Unknown macro id %r", macro_id)
            return
        with lock:
            try:
                macro_runner.execute(macro, global_skill_prefix=config.skill_prefix)
            except Exception as exc:
                _LOGGER.warning("Failed to execute macro %r: %s", macro_id, exc)

    def _on_macro(macro_id: str) -> None:
        threading.Thread(target=_run_macro, args=(macro_id,), daemon=True).start()

    return _on_macro


def main() -> int:
    """Run the G9N9N key-mapping daemon with automatic reconnect."""
    def _handle_sigterm(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _handle_sigterm)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    config_path = DEFAULT_CONFIG_PATH
    config = load_config(config_path)
    runner = SubprocessCommandRunner()
    switch_mic_handler = make_switch_mic_handler(runner)
    sink = EvdevUInputSink()
    macro_runner = CommandMacroRunner(
        runner=runner,
        sink=sink,
        recent_macro_ids=config.recent_macro_ids,
        on_mru_update=lambda _recent_ids: _persist_mru(config),
    )
    macro_handler = make_macro_handler(config, macro_runner)
    palette = PaletteController(
        config=config,
        macro_runner=macro_runner,
        state_path=config_path.parent / "palette_state.json",
    )

    hex_bin = find_hex_binary() if config.hex_mode in ("auto", "cli") else None
    voice_controller: VoiceController | None = None
    if hex_bin is not None:
        _LOGGER.info("Using Hex CLI dictation control via %s", hex_bin)
        hex_voice_cb = make_hex_voice_handler(
            hex_bin,
            runner=runner,
            print_mode_fn=lambda: palette.is_open,
            on_transcript=palette.set_query,
        )

        def _on_dictation(active: bool) -> None:
            if active and palette.is_open:
                palette.enable_voice_capture()
            hex_voice_cb(active)

        voice_controller = VoiceController(
            voice_mode=config.voice_mode,
            auto_reopen=config.auto_reopen,
            max_recording_s=config.max_recording_s,
            on_dictation=_on_dictation,
            on_reopen_mic=lambda: reopen_atvvoice_mic(runner),
        )
    else:
        _LOGGER.info("Using %s hotkey fallback for voice control", config.hex_hotkey)

    def _persist_mru(cfg: AppConfig) -> None:
        try:
            save_config(cfg)
        except Exception as exc:
            _LOGGER.warning("Failed to persist MRU macro history: %s", exc)

    def _on_voice_skill(active: bool) -> None:
        if active:
            if palette.is_open and palette.snapshot().get("voice_capture"):
                palette.close()
            else:
                palette.open_voice_skill()
    stop_event = threading.Event()
    dbus_thread: threading.Thread | None = None
    if voice_controller is not None:
        dbus_thread = threading.Thread(
            target=watch_atvvoice_mic,
            args=(voice_controller.handle_atvvoice_state, stop_event),
            daemon=True,
        )
        dbus_thread.start()

    try:
        run_daemon(
            list_devices=list_evdev_devices,
            open_source=EvdevInputSource,
            sink=sink,
            stop_event=stop_event,
            mapper_factory=lambda: KeyMapper.from_config(
                sink,
                config,
                on_voice_active=(
                    None if voice_controller is None else voice_controller.handle_button_event
                ),
                on_switch_mic=switch_mic_handler,
                on_tick=None if voice_controller is None else voice_controller.tick,
                on_macro=macro_handler,
                palette=palette,
                on_voice_skill=_on_voice_skill,
            ),
        )
    except KeyboardInterrupt:
        return 0
    finally:
        stop_event.set()
        if dbus_thread is not None:
            dbus_thread.join(timeout=1.5)
        sink.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
