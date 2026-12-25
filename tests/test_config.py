"""Tests for AppConfig persistence, defaults, validation, and atvvoice env generation."""

import json
from pathlib import Path
import tempfile
import unittest

from g9n9n_remote.config import (
    AppConfig,
    CommandMacro,
    DEFAULT_BUTTON_MAPPINGS,
    is_valid_action,
    load_config,
    save_config,
    write_atvvoice_env,
)


class TestAppConfig(unittest.TestCase):
    def test_defaults_match_expected_values(self) -> None:
        cfg = AppConfig()
        self.assertEqual(cfg.mac, "")
        self.assertEqual(cfg.gain_db, 0)
        self.assertEqual(cfg.frame_timeout_s, 0)
        self.assertEqual(cfg.keep_alive_s, 10)
        self.assertEqual(cfg.voice_mode, "hold_to_talk")
        self.assertFalse(cfg.auto_reopen)
        self.assertTrue(cfg.notify_connection)
        self.assertEqual(cfg.max_recording_s, 0)
        self.assertEqual(cfg.long_press_threshold_s, 0.5)
        self.assertEqual(cfg.hex_mode, "auto")
        self.assertEqual(cfg.hex_hotkey, "Ctrl+Alt+Space")
        self.assertEqual(cfg.button_mappings, DEFAULT_BUTTON_MAPPINGS)
        for expected_action in (
            "ctrl_c",
            "shift_tab",
            "alt_tab",
            "ctrl_u",
            "page_up",
            "page_down",
            "enter",
            "esc",
            "switch_mic",
        ):
            self.assertIn(expected_action, cfg.button_mappings.values())

    def test_load_config_returns_defaults_when_file_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_path = Path(tmpdir) / "nonexistent" / "config.json"
            cfg = load_config(missing_path)
            self.assertEqual(cfg, AppConfig())

    def test_load_config_fills_missing_fields_and_merges_button_mappings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "mac": "AA:BB:CC:DD:EE:FF",
                        "gain_db": 6,
                        "button_mappings": {"mute": "esc"},
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_config(config_path)
            self.assertEqual(cfg.mac, "AA:BB:CC:DD:EE:FF")
            self.assertEqual(cfg.gain_db, 6)
            self.assertEqual(cfg.keep_alive_s, 10)
            self.assertEqual(cfg.voice_mode, "hold_to_talk")
            self.assertEqual(cfg.button_mappings["mute"], "esc")
            self.assertEqual(cfg.button_mappings["home"], "shift_tab")
            self.assertEqual(cfg.button_mappings["input"], "switch_mic")

    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "nested" / "config.json"
            original = AppConfig(
                mac="70:4f:08:22:19:86",
                gain_db=20,
                frame_timeout_s=3,
                keep_alive_s=15,
                voice_mode="toggle",
                auto_reopen=True,
                notify_connection=False,
                max_recording_s=120,
                long_press_threshold_s=0.75,
                hex_mode="hotkey",
                hex_hotkey="Ctrl+Alt+Space",
                button_mappings={**DEFAULT_BUTTON_MAPPINGS, "youtube": "ctrl_c"},
            )
            saved_path = save_config(original, config_path)
            self.assertEqual(saved_path, config_path)
            self.assertTrue(config_path.is_file())

            loaded = load_config(config_path)
            self.assertEqual(loaded, original)

    def test_validation_rejects_invalid_values(self) -> None:
        with self.assertRaises(ValueError):
            AppConfig(voice_mode="invalid_mode")
        with self.assertRaises(ValueError):
            AppConfig(hex_mode="invalid_hex_mode")
        with self.assertRaises(ValueError):
            AppConfig(long_press_threshold_s=0)
        with self.assertRaises(ValueError):
            AppConfig(frame_timeout_s=-1)
        with self.assertRaises(ValueError):
            AppConfig(keep_alive_s=-5)
        with self.assertRaises(ValueError):
            AppConfig(max_recording_s=-1)
        with self.assertRaises(TypeError):
            AppConfig(gain_db=True)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            AppConfig(notify_connection="yes")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            AppConfig(mac="not-a-mac")
        with self.assertRaises(ValueError):
            AppConfig(mac="AA:BB:CC:DD:EE:GG")
        with self.assertRaises(ValueError):
            AppConfig(mac="AA:BB:CC:DD:EE")
        with self.assertRaises(ValueError):
            AppConfig(button_mappings={"unknown_button": "esc"})
        with self.assertRaises(ValueError):
            AppConfig(button_mappings={"mute": "unknown_action"})

        # Valid edge cases: back button and switch_mic/none actions
        cfg = AppConfig(button_mappings={"back": "none", "mute": "switch_mic"})
        self.assertEqual(cfg.button_mappings["back"], "none")
        self.assertEqual(cfg.button_mappings["mute"], "switch_mic")

    def test_write_atvvoice_env_with_mac(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / "atvvoice" / "env"
            cfg = AppConfig(
                mac="70:4f:08:22:19:86",
                gain_db=6,
                frame_timeout_s=2,
                keep_alive_s=15,
            )
            written = write_atvvoice_env(cfg, env_path)
            self.assertEqual(written, env_path)
            content = env_path.read_text(encoding="utf-8")
            self.assertIn("G9N9N_MAC=70:4f:08:22:19:86", content)
            self.assertIn("G9N9N_GAIN=6", content)
            self.assertIn("G9N9N_FRAME_TIMEOUT=2", content)
            self.assertIn("G9N9N_KEEP_ALIVE=15", content)
            self.assertIn(
                "ATVVOICE_ARGS=--device 70:4f:08:22:19:86 --frame-timeout 2 --gain 6 --keep-alive 15",
                content,
            )

    def test_write_atvvoice_env_omits_device_flag_when_mac_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / "env"
            cfg = AppConfig(mac="", gain_db=0, frame_timeout_s=0, keep_alive_s=10)
            write_atvvoice_env(cfg, env_path)
            content = env_path.read_text(encoding="utf-8")
            self.assertIn("G9N9N_MAC=", content)
            self.assertIn(
                "ATVVOICE_ARGS=--frame-timeout 0 --gain 0 --keep-alive 10",
                content,
            )
            self.assertNotIn("--device", content)

    def test_save_config_and_write_env_use_atomic_replace_without_leftover_tmp(self) -> None:
        from unittest.mock import patch
        import os

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cfg = AppConfig(mac="AA:BB:CC:DD:EE:FF")
            config_path = tmp / "config.json"
            env_path = tmp / "env"

            with patch("g9n9n_remote.config.os.replace", wraps=os.replace) as mock_replace:
                save_config(cfg, config_path)
                write_atvvoice_env(cfg, env_path)

            self.assertEqual(mock_replace.call_count, 2)
            self.assertEqual(sorted(p.name for p in tmp.iterdir()), ["config.json", "env"])

    def test_default_macros_and_legacy_from_dict_backfill(self) -> None:
        cfg = AppConfig()
        self.assertEqual([m.id for m in cfg.macros], ["usage", "compact", "clear"])
        self.assertTrue(all(m.pinned for m in cfg.macros))
        self.assertEqual(cfg.recent_macro_ids, [])

        legacy = AppConfig.from_dict({"mac": "AA:BB:CC:DD:EE:FF", "gain_db": 3})
        self.assertEqual([m.id for m in legacy.macros], ["usage", "compact", "clear"])
        self.assertTrue(all(m.pinned for m in legacy.macros))
        self.assertEqual(legacy.recent_macro_ids, [])

    def test_is_valid_action_and_button_mappings_accept_palette_and_macro(self) -> None:
        self.assertTrue(is_valid_action("open_palette"))
        self.assertTrue(is_valid_action("macro:usage"))
        self.assertFalse(is_valid_action("macro:"))
        self.assertFalse(is_valid_action("macro:   "))
        self.assertFalse(is_valid_action("unknown_action"))

        cfg = AppConfig(
            button_mappings={"youtube": "macro:usage", "netflix": "open_palette"},
            macros=[
                CommandMacro(
                    id="usage",
                    label="Usage",
                    command="usage",
                    prefix="/",
                    auto_enter=True,
                    pinned=True,
                    aliases=["use age"],
                    source="builtin",
                )
            ],
            recent_macro_ids=["usage"],
        )
        self.assertEqual(cfg.button_mappings["youtube"], "macro:usage")
        self.assertEqual(cfg.button_mappings["netflix"], "open_palette")

        with self.assertRaises(ValueError):
            AppConfig(button_mappings={"youtube": "macro:"})
        with self.assertRaises(ValueError):
            AppConfig(button_mappings={"youtube": "macro:  "})

    def test_macros_and_recent_ids_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.json"
            original = AppConfig(
                button_mappings={"youtube": "macro:deploy", "netflix": "open_palette"},
                macros=[
                    CommandMacro(
                        id="deploy",
                        label="Deploy",
                        command="deploy-prod",
                        prefix="$",
                        auto_enter=False,
                        pinned=True,
                        aliases=["deploy prod"],
                        source="codex",
                    )
                ],
                recent_macro_ids=["deploy"],
            )
            save_config(original, config_path)
            loaded = load_config(config_path)
            self.assertEqual(loaded, original)


if __name__ == "__main__":
    unittest.main()
