"""Unit tests for the GNOME Tray launcher, fallback mode, and .desktop entry."""

from __future__ import annotations

import configparser
from pathlib import Path
import signal
import sys
import threading
import time
import tomllib
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent


class _FakeBackend:
    def __init__(self, status: dict | None = None) -> None:
        self.status = status or {
            "sources": [
                {
                    "node_id": 55,
                    "name": "atvvoice.source",
                    "description": "Chromecast Remote",
                    "is_default": True,
                    "is_remote": True,
                }
            ],
            "services": {
                "atvvoice.service": "active",
                "g9n9n-remote.service": "active",
            },
            "g9n9n_connected": True,
        }
        self.switch_calls = 0
        self.restarted_services: list[str] = []

    def get_status(self) -> dict:
        return self.status

    def switch_mic(self) -> dict:
        self.switch_calls += 1
        return {"ok": True}

    def restart_service(self, service: str) -> dict:
        self.restarted_services.append(service)
        return {"ok": True, "service": service}


class _FakeServer:
    def __init__(self, backend: _FakeBackend | None = None, url: str = "http://127.0.0.1:8765") -> None:
        self.backend = backend or _FakeBackend()
        self.url = url
        self.served = threading.Event()
        self.shutdown_called = False
        self.closed = False

    def serve_forever(self) -> None:
        self.served.set()

    def shutdown(self) -> None:
        self.shutdown_called = True

    def server_close(self) -> None:
        self.closed = True


class _FakeMenuItem:
    def __init__(self, label: str = "") -> None:
        self._label = label
        self.sensitive = True
        self.visible = False
        self._signals: dict[str, list] = {}

    def set_sensitive(self, value: bool) -> None:
        self.sensitive = value

    def set_label(self, label: str) -> None:
        self._label = label

    def get_label(self) -> str:
        return self._label

    def show(self) -> None:
        self.visible = True

    def connect(self, signal: str, callback) -> None:
        self._signals.setdefault(signal, []).append(callback)

    def activate(self) -> None:
        for cb in self._signals.get("activate", []):
            cb(self)


class _FakeMenu:
    def __init__(self) -> None:
        self.items: list[_FakeMenuItem] = []

    def append(self, item: _FakeMenuItem) -> None:
        self.items.append(item)


def _make_fake_gi(*, with_ayatana: bool = True):
    fake_gi = types.ModuleType("gi")
    required_versions: list[tuple[str, str]] = []

    def require_version(namespace: str, version: str) -> None:
        if namespace == "AyatanaAppIndicator3" and not with_ayatana:
            raise ValueError("Namespace AyatanaAppIndicator3 not available")
        required_versions.append((namespace, version))

    fake_gi.require_version = require_version  # type: ignore[attr-defined]
    fake_gi.required_versions = required_versions  # type: ignore[attr-defined]

    fake_repo = types.ModuleType("gi.repository")

    fake_gtk = types.SimpleNamespace(
        Menu=_FakeMenu,
        MenuItem=_FakeMenuItem,
        SeparatorMenuItem=lambda: _FakeMenuItem("---"),
        main=MagicMock(),
        main_quit=MagicMock(),
    )

    timeouts: list[tuple[int, object]] = []
    idle_calls: list[tuple[object, tuple[object, ...]]] = []

    def timeout_add_seconds(interval: int, callback) -> int:
        timeouts.append((interval, callback))
        return len(timeouts)

    def idle_add(callback, *args) -> int:
        idle_calls.append((callback, args))
        callback(*args)
        return len(idle_calls)

    fake_glib = types.SimpleNamespace(
        timeout_add_seconds=timeout_add_seconds,
        idle_add=idle_add,
        timeouts=timeouts,
        idle_calls=idle_calls,
    )

    indicator_instance = MagicMock()
    indicator_cls = MagicMock()
    indicator_cls.new.return_value = indicator_instance
    fake_indicator_mod = types.SimpleNamespace(
        Indicator=indicator_cls,
        IndicatorCategory=types.SimpleNamespace(APPLICATION_STATUS="APP_STATUS"),
        IndicatorStatus=types.SimpleNamespace(ACTIVE="ACTIVE"),
    )

    fake_repo.Gtk = fake_gtk  # type: ignore[attr-defined]
    fake_repo.GLib = fake_glib  # type: ignore[attr-defined]
    if with_ayatana:
        fake_repo.AyatanaAppIndicator3 = fake_indicator_mod  # type: ignore[attr-defined]
    else:
        fake_repo.AppIndicator3 = fake_indicator_mod  # type: ignore[attr-defined]

    fake_gi.repository = fake_repo  # type: ignore[attr-defined]
    return fake_gi, fake_repo, fake_gtk, fake_glib, fake_indicator_mod, indicator_instance


class TestBuildTraySummary(unittest.TestCase):
    def test_summary_shows_active_mic_remote_and_service_states(self) -> None:
        from g9n9n_remote.tray import build_tray_summary

        summary = build_tray_summary(
            {
                "sources": [
                    {
                        "node_id": 10,
                        "name": "alsa_input.pci",
                        "description": "Built-in Audio",
                        "is_default": False,
                        "is_remote": False,
                    },
                    {
                        "node_id": 55,
                        "name": "atvvoice.source",
                        "description": "Chromecast Remote",
                        "is_default": True,
                        "is_remote": True,
                    },
                ],
                "services": {
                    "atvvoice.service": "active",
                    "g9n9n-remote.service": "active",
                },
                "g9n9n_connected": True,
            }
        )

        self.assertIn("Chromecast Remote", summary)
        self.assertIn("Connected", summary)
        self.assertIn("active", summary.lower())

    def test_summary_handles_disconnected_remote_and_missing_fields(self) -> None:
        from g9n9n_remote.tray import build_tray_summary

        summary = build_tray_summary(
            {
                "sources": [],
                "services": {"atvvoice.service": "inactive", "g9n9n-remote.service": "failed"},
                "g9n9n_connected": False,
            }
        )

        self.assertIn("None", summary)
        self.assertIn("Disconnected", summary)
        self.assertIn("inactive", summary)


class TestTrayLauncherAndFallback(unittest.TestCase):
    def test_fallback_when_gi_missing_opens_browser_and_serves(self) -> None:
        from g9n9n_remote import tray

        fake_server = _FakeServer()
        opened_urls: list[str] = []
        stop_event = threading.Event()
        stop_event.set()

        with patch.dict(sys.modules, {"gi": None, "gi.repository": None}):
            exit_code = tray.main(
                ["--port", "8765"],
                server_factory=lambda host, port: fake_server,
                browser_opener=opened_urls.append,
                stop_event=stop_event,
            )

        self.assertEqual(exit_code, 0)
        self.assertTrue(fake_server.served.is_set())
        self.assertEqual(opened_urls, ["http://127.0.0.1:8765"])
        self.assertTrue(fake_server.shutdown_called)
        self.assertTrue(fake_server.closed)

    def test_no_tray_and_no_browser_skips_browser_open(self) -> None:
        from g9n9n_remote import tray

        fake_server = _FakeServer(url="http://127.0.0.1:9999")
        opened_urls: list[str] = []
        stop_event = threading.Event()
        stop_event.set()

        exit_code = tray.main(
            ["--port", "9999", "--no-tray", "--no-browser"],
            server_factory=lambda host, port: fake_server,
            browser_opener=opened_urls.append,
            stop_event=stop_event,
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(opened_urls, [])
        self.assertTrue(fake_server.shutdown_called)

    def test_tray_mode_with_ayatana_builds_menu_refreshes_and_quits(self) -> None:
        from g9n9n_remote import tray

        fake_gi, fake_repo, fake_gtk, fake_glib, _, indicator = _make_fake_gi(with_ayatana=True)
        fake_backend = _FakeBackend()
        fake_server = _FakeServer(backend=fake_backend)
        opened_urls: list[str] = []

        def run_gtk_main() -> None:
            # Verify periodic refresh callback works asynchronously via GLib.idle_add
            self.assertEqual(len(fake_glib.timeouts), 1)
            interval, refresh_cb = fake_glib.timeouts[0]
            self.assertEqual(interval, 5)
            fake_backend.status["g9n9n_connected"] = False
            self.assertTrue(refresh_cb())

            deadline = time.monotonic() + 1.0
            while len(fake_glib.idle_calls) < 1 and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertGreaterEqual(len(fake_glib.idle_calls), 1)

            menu = indicator.set_menu.call_args[0][0]
            labels = [item.get_label() for item in menu.items]
            self.assertFalse(menu.items[0].sensitive)
            self.assertIn("Disconnected", menu.items[0].get_label())

            switch_item = next(i for i in menu.items if i.get_label() == "Switch Microphone")
            switch_item.activate()
            deadline = time.monotonic() + 1.0
            while fake_backend.switch_calls < 1 and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(fake_backend.switch_calls, 1)

            restart_item = next(i for i in menu.items if i.get_label() == "Restart ATVVoice")
            restart_item.activate()
            deadline = time.monotonic() + 1.0
            while len(fake_backend.restarted_services) < 1 and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(fake_backend.restarted_services, ["atvvoice.service"])

            open_item = next(i for i in menu.items if i.get_label() == "Open Control Center")
            open_item.activate()
            self.assertEqual(opened_urls, ["http://127.0.0.1:8765"])

            # Verify SIGTERM handler schedules quit_tray via GLib.idle_add
            sigterm_handler = signal.getsignal(signal.SIGTERM)
            self.assertTrue(callable(sigterm_handler))
            idle_before = len(fake_glib.idle_calls)
            sigterm_handler(signal.SIGTERM, None)
            self.assertGreater(len(fake_glib.idle_calls), idle_before)

            quit_item = next(i for i in menu.items if i.get_label() == "Quit")
            quit_item.activate()
            self.assertIn("Quit", labels)

        fake_gtk.main.side_effect = run_gtk_main

        with patch.dict(sys.modules, {"gi": fake_gi, "gi.repository": fake_repo}):
            exit_code = tray.main(
                [],
                server_factory=lambda host, port: fake_server,
                browser_opener=opened_urls.append,
            )

        self.assertEqual(exit_code, 0)
        self.assertGreaterEqual(fake_gtk.main_quit.call_count, 1)
        self.assertTrue(fake_server.shutdown_called)
        self.assertTrue(fake_server.closed)

    def test_tray_mode_falls_back_to_appindicator3_when_ayatana_missing(self) -> None:
        from g9n9n_remote import tray

        fake_gi, fake_repo, fake_gtk, _, _, indicator = _make_fake_gi(with_ayatana=False)
        fake_server = _FakeServer()

        with patch.dict(sys.modules, {"gi": fake_gi, "gi.repository": fake_repo}):
            exit_code = tray.main(
                [],
                server_factory=lambda host, port: fake_server,
                browser_opener=lambda url: None,
            )

        self.assertEqual(exit_code, 0)
        indicator.set_menu.assert_called_once()


class TestDesktopEntryAndScript(unittest.TestCase):
    def test_desktop_entry_has_required_fields(self) -> None:
        desktop_path = ROOT / "deploy" / "g9n9n-remote-ui.desktop"
        self.assertTrue(desktop_path.is_file(), "deploy/g9n9n-remote-ui.desktop must exist")

        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str  # preserve case
        parser.read(desktop_path, encoding="utf-8")

        self.assertIn("Desktop Entry", parser.sections())
        entry = parser["Desktop Entry"]
        self.assertEqual(entry.get("Type"), "Application")
        self.assertEqual(entry.get("Name"), "G9N9N Control Center")
        self.assertEqual(entry.get("Exec"), "g9n9n-remote-ui")
        self.assertEqual(entry.get("Icon"), "g9n9n-remote")
        self.assertEqual(entry.get("Categories"), "Utility;AudioVideo;")
        self.assertEqual(entry.get("Terminal"), "false")

    def test_pyproject_declares_g9n9n_remote_ui_script(self) -> None:
        pyproject_path = ROOT / "pyproject.toml"
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        scripts = data["project"]["scripts"]
        self.assertEqual(scripts.get("g9n9n-remote-ui"), "g9n9n_remote.tray:main")


if __name__ == "__main__":
    unittest.main()
