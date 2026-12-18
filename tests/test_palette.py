"""Tests for Quick Command Palette state machine, KeyMapper interception, and ControlBackend."""

from __future__ import annotations

from pathlib import Path
import tempfile
import threading
import time
import unittest

from g9n9n_remote.config import AppConfig, CommandMacro, load_config
from g9n9n_remote.control_backend import ControlBackend
from g9n9n_remote.events import KeyEvent
from g9n9n_remote.keycodes import (
    KEY_BACK,
    KEY_DOWN,
    KEY_ENTER,
    KEY_ESC,
    KEY_HOME,
    KEY_LEFT,
    KEY_LEFTCTRL,
    KEY_LEFTSHIFT,
    KEY_RIGHT,
    KEY_SELECT,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_UP,
    KEY_V,
)
from g9n9n_remote.macro_runner import CommandMacroRunner
from g9n9n_remote.mapper import KeyMapper
from g9n9n_remote.palette import PaletteController
from g9n9n_remote.skill_discovery import DiscoveredCommand
from g9n9n_remote.system import CommandResult


class RecordingSink:
    def __init__(self) -> None:
        self.events: list[tuple[str, int, int]] = []

    def write_key(self, code: int, value: int) -> None:
        self.events.append(("key", code, value))

    def syn(self) -> None:
        self.events.append(("syn", 0, 0))


class FakeCommandRunner:
    def __init__(self, returncode: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.returncode = returncode

    def run(self, args: list[str], *, timeout_s: float = 5.0) -> CommandResult:
        self.calls.append(list(args))
        return CommandResult(args=list(args), returncode=self.returncode, stdout="", stderr="")


def _sample_config() -> AppConfig:
    return AppConfig(
        macros=[
            CommandMacro(
                id="usage",
                label="/usage",
                command="usage",
                prefix="/",
                auto_enter=True,
                pinned=True,
                aliases=["usage"],
                source="builtin",
            ),
            CommandMacro(
                id="compact",
                label="/compact",
                command="compact",
                prefix="/",
                auto_enter=True,
                pinned=True,
                aliases=["compact"],
                source="builtin",
            ),
            CommandMacro(
                id="review",
                label="/review",
                command="review",
                prefix="/",
                auto_enter=False,
                pinned=False,
                aliases=["code review"],
                source="custom",
            ),
        ],
        recent_macro_ids=["compact"],
        button_mappings={"home": "open_palette"},
    )


def _sample_discovered() -> list[DiscoveredCommand]:
    return [
        DiscoveredCommand(
            id="codex:$tdd",
            label="$tdd",
            command="tdd",
            prefix="$",
            source="codex",
            description="Test-driven development workflow",
            aliases=("test driven",),
            auto_enter=True,
        ),
        DiscoveredCommand(
            id="claude:/commit",
            label="/commit",
            command="commit",
            prefix="/",
            source="claude",
            description="Create a git commit",
            aliases=("git commit",),
            auto_enter=True,
        ),
    ]


class TestPaletteController(unittest.TestCase):
    def test_open_defaults_to_pinned_tab_and_cycles_tabs(self) -> None:
        config = _sample_config()
        palette = PaletteController(
            config=config,
            discovered_commands=_sample_discovered(),
        )

        self.assertFalse(palette.is_open)
        palette.open()
        self.assertTrue(palette.is_open)
        self.assertEqual(palette.active_tab, "pinned")

        snap = palette.snapshot()
        self.assertTrue(snap["is_open"])
        self.assertEqual(snap["active_tab"], "pinned")
        self.assertEqual([item["id"] for item in snap["items"]], ["usage", "compact"])

        palette.next_tab()
        self.assertEqual(palette.active_tab, "recent")
        self.assertEqual([item["id"] for item in palette.snapshot()["items"]], ["compact"])

        palette.next_tab()
        self.assertEqual(palette.active_tab, "all")
        all_ids = [item["id"] for item in palette.snapshot()["items"]]
        self.assertEqual(all_ids, ["usage", "compact", "review", "codex:$tdd", "claude:/commit"])

        palette.next_tab()
        self.assertEqual(palette.active_tab, "pinned")

        palette.prev_tab()
        self.assertEqual(palette.active_tab, "all")
        palette.prev_tab()
        self.assertEqual(palette.active_tab, "recent")
        palette.prev_tab()
        self.assertEqual(palette.active_tab, "pinned")

    def test_move_up_and_down_navigate_items(self) -> None:
        palette = PaletteController(
            config=_sample_config(),
            discovered_commands=_sample_discovered(),
        )
        palette.open()
        self.assertEqual(palette.selected_index, 0)

        palette.move_down()
        self.assertEqual(palette.selected_index, 1)

        palette.move_down()
        self.assertEqual(palette.selected_index, 0)

        palette.move_up()
        self.assertEqual(palette.selected_index, 1)

        palette.move_up()
        self.assertEqual(palette.selected_index, 0)

    def test_all_tab_set_query_filters_by_fuzzy_score_and_resets_cursor(self) -> None:
        palette = PaletteController(
            config=_sample_config(),
            discovered_commands=_sample_discovered(),
        )
        palette.open()
        palette.next_tab()
        palette.next_tab()
        self.assertEqual(palette.active_tab, "all")

        palette.move_down()
        palette.move_down()
        self.assertEqual(palette.selected_index, 2)

        palette.set_query("test driven")
        snap = palette.snapshot()
        self.assertEqual(snap["query"], "test driven")
        self.assertEqual(snap["selected_index"], 0)
        self.assertGreaterEqual(len(snap["items"]), 1)
        self.assertEqual(snap["items"][0]["id"], "codex:$tdd")

        palette.set_query("zzzz_nonexistent_zzzz")
        empty_snap = palette.snapshot()
        self.assertEqual(empty_snap["items"], [])
        self.assertEqual(empty_snap["selected_index"], 0)

    def test_confirm_executes_selected_macro_updates_mru_and_closes(self) -> None:
        config = _sample_config()
        runner = FakeCommandRunner()
        sink = RecordingSink()
        saved_mru: list[list[str]] = []
        macro_runner = CommandMacroRunner(
            runner=runner,
            sink=sink,
            recent_macro_ids=config.recent_macro_ids,
            on_mru_update=saved_mru.append,
        )
        palette = PaletteController(
            config=config,
            macro_runner=macro_runner,
            discovered_commands=_sample_discovered(),
        )

        palette.open()
        palette.next_tab()
        palette.next_tab()
        palette.set_query("tdd")
        executed = palette.confirm()

        self.assertIsNotNone(executed)
        self.assertEqual(executed.id, "codex:$tdd")
        self.assertFalse(palette.is_open)
        self.assertEqual(runner.calls, [["wl-copy", "--", "$tdd"]])
        self.assertEqual(config.recent_macro_ids, ["codex:$tdd", "compact"])
        self.assertEqual(saved_mru, [["codex:$tdd", "compact"]])

        # Confirming on Recent tab now has codex:$tdd at index 0
        palette.open()
        palette.next_tab()
        self.assertEqual(
            [item["id"] for item in palette.snapshot()["items"]],
            ["codex:$tdd", "compact"],
        )


class TestKeyMapperPaletteInterception(unittest.TestCase):
    def test_open_palette_and_interception_blocks_terminal_keys_until_closed(self) -> None:
        config = _sample_config()
        runner = FakeCommandRunner()
        sink = RecordingSink()
        macro_runner = CommandMacroRunner(
            runner=runner,
            sink=sink,
            recent_macro_ids=config.recent_macro_ids,
        )
        palette = PaletteController(
            config=config,
            macro_runner=macro_runner,
            discovered_commands=_sample_discovered(),
        )
        mapper = KeyMapper.from_config(sink, config, palette=palette)

        # Toggle open with HOME (mapped to open_palette)
        mapper.handle_event(KeyEvent(code=KEY_HOME, value=KEY_STATE_PRESS, timestamp=1.0))
        mapper.handle_event(KeyEvent(code=KEY_HOME, value=KEY_STATE_RELEASE, timestamp=1.1))
        self.assertTrue(palette.is_open)
        self.assertEqual(sink.events, [])

        # D-pad navigation while open should NOT emit terminal keys
        mapper.handle_event(KeyEvent(code=KEY_DOWN, value=KEY_STATE_PRESS, timestamp=1.2))
        mapper.handle_event(KeyEvent(code=KEY_DOWN, value=KEY_STATE_RELEASE, timestamp=1.3))
        self.assertEqual(palette.selected_index, 1)
        self.assertEqual(sink.events, [])

        mapper.handle_event(KeyEvent(code=KEY_RIGHT, value=KEY_STATE_PRESS, timestamp=1.4))
        mapper.handle_event(KeyEvent(code=KEY_RIGHT, value=KEY_STATE_RELEASE, timestamp=1.5))
        self.assertEqual(palette.active_tab, "recent")
        self.assertEqual(sink.events, [])

        mapper.handle_event(KeyEvent(code=KEY_LEFT, value=KEY_STATE_PRESS, timestamp=1.6))
        mapper.handle_event(KeyEvent(code=KEY_LEFT, value=KEY_STATE_RELEASE, timestamp=1.7))
        self.assertEqual(palette.active_tab, "pinned")
        self.assertEqual(sink.events, [])

        # Back closes palette without emitting ESC or running macro
        mapper.handle_event(KeyEvent(code=KEY_BACK, value=KEY_STATE_PRESS, timestamp=1.8))
        mapper.handle_event(KeyEvent(code=KEY_BACK, value=KEY_STATE_RELEASE, timestamp=1.9))
        self.assertFalse(palette.is_open)
        self.assertEqual(sink.events, [])
        self.assertEqual(runner.calls, [])

        # Normal terminal mapping resumes immediately after close
        mapper.handle_event(KeyEvent(code=KEY_UP, value=KEY_STATE_PRESS, timestamp=2.0))
        mapper.handle_event(KeyEvent(code=KEY_UP, value=KEY_STATE_RELEASE, timestamp=2.1))
        self.assertEqual(
            sink.events,
            [
                ("key", KEY_UP, KEY_STATE_PRESS),
                ("syn", 0, 0),
                ("key", KEY_UP, KEY_STATE_RELEASE),
                ("syn", 0, 0),
            ],
        )

    def test_select_in_palette_executes_macro_updates_mru_and_closes_without_stray_enter(self) -> None:
        config = _sample_config()
        runner = FakeCommandRunner()
        sink = RecordingSink()
        macro_runner = CommandMacroRunner(
            runner=runner,
            sink=sink,
            recent_macro_ids=config.recent_macro_ids,
        )
        palette = PaletteController(
            config=config,
            macro_runner=macro_runner,
            discovered_commands=_sample_discovered(),
        )
        mapper = KeyMapper.from_config(sink, config, palette=palette)

        mapper.handle_event(KeyEvent(code=KEY_HOME, value=KEY_STATE_PRESS, timestamp=1.0))
        mapper.handle_event(KeyEvent(code=KEY_HOME, value=KEY_STATE_RELEASE, timestamp=1.1))
        self.assertTrue(palette.is_open)

        # Select index 0 ('usage') and release select
        mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS, timestamp=1.2))
        mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_RELEASE, timestamp=1.3))

        self.assertFalse(palette.is_open)
        self.assertEqual(runner.calls, [["wl-copy", "--", "/usage"]])
        self.assertEqual(config.recent_macro_ids, ["usage", "compact"])
        # Only Ctrl+Shift+V + Enter from macro_runner; no stray KEY_ENTER release from mapper
        self.assertEqual(
            sink.events,
            [
                ("key", KEY_LEFTCTRL, KEY_STATE_PRESS),
                ("key", KEY_LEFTSHIFT, KEY_STATE_PRESS),
                ("key", KEY_V, KEY_STATE_PRESS),
                ("syn", 0, 0),
                ("key", KEY_V, KEY_STATE_RELEASE),
                ("key", KEY_LEFTSHIFT, KEY_STATE_RELEASE),
                ("key", KEY_LEFTCTRL, KEY_STATE_RELEASE),
                ("syn", 0, 0),
                ("key", KEY_ENTER, KEY_STATE_PRESS),
                ("syn", 0, 0),
                ("key", KEY_ENTER, KEY_STATE_RELEASE),
                ("syn", 0, 0),
            ],
        )

        # Normal select works again after close
        sink.events.clear()
        mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS, timestamp=2.0))
        mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_RELEASE, timestamp=2.1))
        self.assertEqual(
            sink.events,
            [
                ("key", KEY_ENTER, KEY_STATE_PRESS),
                ("syn", 0, 0),
                ("key", KEY_ENTER, KEY_STATE_RELEASE),
                ("syn", 0, 0),
            ],
        )


class TestControlBackendPalette(unittest.TestCase):
    def test_control_backend_exposes_palette_snapshot_and_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            config_path = tmp_dir / "config.json"
            env_path = tmp_dir / "env"
            runner = FakeCommandRunner()
            sink = RecordingSink()
            config = _sample_config()
            macro_runner = CommandMacroRunner(
                runner=runner,
                sink=sink,
                recent_macro_ids=config.recent_macro_ids,
            )
            palette = PaletteController(
                config=config,
                macro_runner=macro_runner,
                discovered_commands=_sample_discovered(),
            )
            backend = ControlBackend(
                runner=runner,
                config_path=config_path,
                env_path=env_path,
                palette=palette,
            )

            snap = backend.get_palette()
            self.assertFalse(snap["is_open"])
            self.assertEqual(snap["active_tab"], "pinned")

            snap = backend.palette_action("open")
            self.assertTrue(snap["is_open"])
            snap = backend.palette_action("next_tab")
            self.assertEqual(snap["active_tab"], "recent")
            snap = backend.palette_action("next_tab")
            self.assertEqual(snap["active_tab"], "all")
            snap = backend.palette_action("set_query", query="commit")
            self.assertEqual(snap["query"], "commit")
            self.assertEqual(snap["items"][0]["id"], "claude:/commit")

            snap = backend.palette_action("confirm")
            self.assertFalse(snap["is_open"])
            self.assertEqual(runner.calls, [["wl-copy", "--", "/commit"]])

            with self.assertRaises(ValueError):
                backend.palette_action("invalid_action")


class TestPaletteResilienceAndSync(unittest.TestCase):
    def test_confirm_catches_macro_runner_error_closes_and_notifies(self) -> None:
        config = _sample_config()
        runner = FakeCommandRunner(returncode=1)
        sink = RecordingSink()
        macro_runner = CommandMacroRunner(
            runner=runner,
            sink=sink,
            recent_macro_ids=config.recent_macro_ids,
        )
        notified: list[dict[str, object]] = []
        palette = PaletteController(
            config=config,
            macro_runner=macro_runner,
            discovered_commands=_sample_discovered(),
            on_state_change=notified.append,
        )
        mapper = KeyMapper.from_config(sink, config, palette=palette)

        mapper.handle_event(KeyEvent(code=KEY_HOME, value=KEY_STATE_PRESS, timestamp=1.0))
        mapper.handle_event(KeyEvent(code=KEY_HOME, value=KEY_STATE_RELEASE, timestamp=1.1))
        self.assertTrue(palette.is_open)

        # Pressing SELECT calls palette.confirm() -> wl-copy fails -> must NOT crash
        mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_PRESS, timestamp=1.2))
        mapper.handle_event(KeyEvent(code=KEY_SELECT, value=KEY_STATE_RELEASE, timestamp=1.3))

        self.assertFalse(palette.is_open)
        self.assertFalse(notified[-1]["is_open"])

    def test_state_path_syncs_across_controllers_and_keymapper_tick(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "palette_state.json"
            daemon_palette = PaletteController(
                config=_sample_config(),
                discovered_commands=_sample_discovered(),
                state_path=state_path,
            )
            web_palette = PaletteController(
                config=_sample_config(),
                discovered_commands=_sample_discovered(),
                state_path=state_path,
            )
            mapper = KeyMapper.from_config(RecordingSink(), _sample_config(), palette=daemon_palette)

            # Web UI opens palette and switches to 'all' tab with query
            web_palette.open()
            web_palette.set_tab("all")
            web_palette.set_query("tdd")
            self.assertTrue(state_path.exists())

            # Daemon KeyMapper.tick() syncs from disk
            mapper.tick(1.0)
            self.assertTrue(daemon_palette.is_open)
            self.assertEqual(daemon_palette.active_tab, "all")
            self.assertEqual(daemon_palette.query, "tdd")

            # Ensure mtime advances before daemon writes
            time.sleep(0.01)
            daemon_palette.close()
            self.assertTrue(web_palette.sync_from_disk())
            self.assertFalse(web_palette.is_open)

    def test_holding_down_in_palette_auto_repeats_via_tick_until_release(self) -> None:
        palette = PaletteController(
            config=_sample_config(),
            discovered_commands=_sample_discovered(),
        )
        mapper = KeyMapper.from_config(RecordingSink(), _sample_config(), palette=palette)
        palette.open()
        palette.set_tab("all")
        self.assertEqual(palette.selected_index, 0)

        mapper.handle_event(KeyEvent(code=KEY_DOWN, value=KEY_STATE_PRESS, timestamp=1.0))
        self.assertEqual(palette.selected_index, 1)

        # Before delay (0.45s), tick should not repeat
        mapper.tick(1.3)
        self.assertEqual(palette.selected_index, 1)

        # After delay, tick repeats
        mapper.tick(1.5)
        self.assertEqual(palette.selected_index, 2)

        # Release stops repeating
        mapper.handle_event(KeyEvent(code=KEY_DOWN, value=KEY_STATE_RELEASE, timestamp=1.55))
        mapper.tick(1.8)
        self.assertEqual(palette.selected_index, 2)

    def test_voice_skill_button_triggers_callback_and_opens_voice_capture_palette(self) -> None:
        cfg = _sample_config()
        cfg.button_mappings["volume_up"] = "voice_skill"
        palette = PaletteController(config=cfg, discovered_commands=_sample_discovered())
        events: list[bool] = []

        def _on_voice_skill(active: bool) -> None:
            events.append(active)
            if active:
                palette.open_voice_skill()

        mapper = KeyMapper.from_config(
            RecordingSink(),
            cfg,
            palette=palette,
            on_voice_skill=_on_voice_skill,
        )
        mapper.handle_event(KeyEvent(code=115, value=KEY_STATE_PRESS, timestamp=1.0))
        mapper.handle_event(KeyEvent(code=115, value=KEY_STATE_RELEASE, timestamp=1.4))

        self.assertEqual(events, [True, False])
        snap = palette.snapshot()
        self.assertTrue(snap["is_open"])
        self.assertEqual(snap["active_tab"], "all")
        self.assertTrue(snap["voice_capture"])

    def test_voice_key_while_palette_open_enables_voice_capture_on_all_tab(self) -> None:
        cfg = _sample_config()
        palette = PaletteController(config=cfg, discovered_commands=_sample_discovered())
        voice_events: list[bool] = []

        def _on_voice(active: bool) -> None:
            voice_events.append(active)
            if active:
                palette.on_voice_started()

        mapper = KeyMapper.from_config(
            RecordingSink(),
            cfg,
            palette=palette,
            on_voice_active=_on_voice,
        )

        # Open palette (defaults to 'pinned', voice_capture=False)
        palette.open()
        self.assertEqual(palette.active_tab, "pinned")
        self.assertFalse(palette.snapshot()["voice_capture"])

        # Press Voice key while palette is open -> switches to 'all' + voice_capture=True
        mapper.handle_event(KeyEvent(code=217, value=KEY_STATE_PRESS, timestamp=2.0))
        mapper.handle_event(KeyEvent(code=217, value=KEY_STATE_RELEASE, timestamp=2.3))

        self.assertEqual(voice_events, [True, False])
        snap = palette.snapshot()
        self.assertTrue(snap["is_open"])
        self.assertEqual(snap["active_tab"], "all")
        self.assertTrue(snap["voice_capture"])

    def test_hex_voice_handler_stop_print_updates_palette_query_when_open(self) -> None:
        from g9n9n_remote.__main__ import make_hex_voice_handler

        class FakeRunner:
            def __init__(self) -> None:
                self.calls: list[tuple[str, ...]] = []

            def run(self, cmd, timeout=5.0):
                self.calls.append(tuple(cmd))
                return CommandResult(args=tuple(cmd), returncode=0, stdout="usage\n", stderr="")

        palette = PaletteController(config=_sample_config(), discovered_commands=_sample_discovered())
        palette.open_voice_skill()
        done = threading.Event()
        received: list[str] = []

        def _on_transcript(text: str) -> None:
            received.append(text)
            palette.set_query(text)
            done.set()

        runner = FakeRunner()
        handler = make_hex_voice_handler(
            "hex",
            runner=runner,
            print_mode_fn=lambda: palette.is_open,
            on_transcript=_on_transcript,
        )
        handler(False)
        self.assertTrue(done.wait(timeout=2.0))
        self.assertEqual(runner.calls, [("hex", "dictation", "stop", "--print")])
        self.assertEqual(received, ["usage"])
        self.assertEqual(palette.query, "usage")
        self.assertEqual(palette.snapshot()["items"][0]["command"], "usage")

    def test_all_tab_deduplicates_identical_prefix_and_command_across_sources(self) -> None:
        cfg = AppConfig(macros=[], skill_prefix="$")
        dups = [
            DiscoveredCommand(id="claude:/ask-matt", label="/ask-matt", command="ask-matt", prefix="/", source="claude"),
            DiscoveredCommand(id="opencode:ask-matt", label="ask-matt", command="ask-matt", prefix="", source="opencode"),
            DiscoveredCommand(id="antigravity:/ask-matt", label="/ask-matt", command="ask-matt", prefix="/", source="antigravity"),
        ]
        palette = PaletteController(config=cfg, discovered_commands=dups)
        palette.open()
        palette.set_tab("all")
        items = palette.snapshot()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["command"], "ask-matt")
        self.assertEqual(items[0]["prefix"], "$")

    def test_release_all_closes_open_palette_on_disconnect(self) -> None:
        palette = PaletteController(config=_sample_config(), discovered_commands=_sample_discovered())
        mapper = KeyMapper.from_config(RecordingSink(), _sample_config(), palette=palette)
        palette.open()
        self.assertTrue(palette.is_open)

        mapper.release_all()
        self.assertFalse(palette.is_open)


if __name__ == "__main__":
    unittest.main()
