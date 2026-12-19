"""Tests for ControlBackend and the local Control Center Web UI."""

from __future__ import annotations

from collections.abc import Sequence
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from g9n9n_remote.config import AppConfig, CommandMacro, load_config
from g9n9n_remote.control_backend import ControlBackend
from g9n9n_remote.discovery import InputDeviceInfo
from g9n9n_remote.macro_runner import CommandMacroRunner
from g9n9n_remote.mapper import ACTION_MAP, BUTTON_KEYCODES
from g9n9n_remote.palette import PaletteController
from g9n9n_remote.skill_discovery import DiscoveredCommand
from g9n9n_remote.system import CommandResult
from g9n9n_remote.web_ui import ControlCenterServer, handle_request

SAMPLE_WPCTL_STATUS = """\
PipeWire 'pipewire-0' [1.0.5, user@host]
Audio
 ├─ Devices:
 │      42. Built-in Audio Analog Stereo
 │
 ├─ Sinks:
 │  *   45. Built-in Audio Analog Stereo          [vol: 0.75]
 │
 └─ Sources:
    *   47. Built-in Audio Analog Stereo          [vol: 0.80]
        63. Chromecast Remote                     [vol: 1.00]
"""


class FakeCommandRunner:
    """In-memory CommandRunner recording invocations and returning canned results."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.results: dict[tuple[str, ...], CommandResult] = {}
        self.default_result = CommandResult(args=(), returncode=0, stdout="", stderr="")

    def set_result(
        self,
        cmd: Sequence[str],
        *,
        returncode: int = 0,
        stdout: str = "",
        stderr: str = "",
    ) -> None:
        key = tuple(cmd)
        self.results[key] = CommandResult(
            args=key,
            returncode=returncode,
            stdout=stdout,
            stderr=stderr,
        )

    def run(self, cmd: Sequence[str], timeout: float | None = 5.0) -> CommandResult:
        key = tuple(cmd)
        self.calls.append(key)
        if key in self.results:
            return self.results[key]
        return CommandResult(
            args=key,
            returncode=self.default_result.returncode,
            stdout=self.default_result.stdout,
            stderr=self.default_result.stderr,
        )


def _make_backend(
    tmp_dir: Path,
    *,
    runner: FakeCommandRunner | None = None,
    devices: list[InputDeviceInfo] | None = None,
    hex_path: str | None = "/home/user/.local/bin/hex",
    atvvoice_path: str | None = "/home/user/.local/bin/atvvoice",
    palette: PaletteController | None = None,
    skills: list[DiscoveredCommand] | None = None,
) -> tuple[ControlBackend, FakeCommandRunner, Path, Path]:
    fake_runner = runner or FakeCommandRunner()
    fake_runner.set_result(["wpctl", "status"], stdout=SAMPLE_WPCTL_STATUS)
    fake_runner.set_result(
        ["systemctl", "--user", "is-active", "atvvoice.service"],
        stdout="active\n",
    )
    fake_runner.set_result(
        ["systemctl", "--user", "is-active", "g9n9n-remote.service"],
        returncode=3,
        stdout="inactive\n",
    )
    config_path = tmp_dir / "config.json"
    env_path = tmp_dir / "atvvoice" / "env"
    device_list = (
        devices
        if devices is not None
        else [
            InputDeviceInfo(
                path="/dev/input/event9",
                name="Chromecast Remote",
                vendor=0x18D1,
                product=0x9450,
            )
        ]
    )
    kwargs: dict[str, object] = {
        "runner": fake_runner,
        "config_path": config_path,
        "env_path": env_path,
        "device_lister": lambda: device_list,
        "hex_finder": lambda: hex_path,
        "atvvoice_finder": lambda: atvvoice_path,
        "uinput_path": str(tmp_dir),  # writable directory in temp space
        "palette": palette,
    }
    if skills is not None:
        kwargs["skill_discoverer"] = lambda: list(skills)
    backend = ControlBackend(**kwargs)  # type: ignore[arg-type]
    return backend, fake_runner, config_path, env_path


class TestControlBackend(unittest.TestCase):
    def test_get_status_returns_sources_services_and_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, _, _ = _make_backend(Path(tmp))
            status = backend.get_status()

            self.assertEqual(len(status["sources"]), 2)
            self.assertEqual(status["sources"][0]["node_id"], 47)
            self.assertTrue(status["sources"][0]["is_default"])
            self.assertTrue(status["sources"][1]["is_remote"])
            self.assertEqual(
                status["services"],
                {
                    "atvvoice.service": "active",
                    "g9n9n-remote.service": "inactive",
                },
            )
            self.assertTrue(status["hex_installed"])
            self.assertTrue(status["atvvoice_installed"])
            self.assertTrue(status["uinput_writable"])
            self.assertTrue(status["g9n9n_connected"])

    def test_get_status_handles_wpctl_failure_and_missing_devices(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeCommandRunner()
            backend, _, _, _ = _make_backend(
                Path(tmp),
                runner=runner,
                devices=[],
                hex_path=None,
                atvvoice_path=None,
            )
            runner.set_result(["wpctl", "status"], returncode=1, stderr="pipewire down")

            status = backend.get_status()
            self.assertEqual(status["sources"], [])
            self.assertIn("pipewire down", status["sources_error"])
            self.assertFalse(status["hex_installed"])
            self.assertFalse(status["atvvoice_installed"])
            self.assertFalse(status["g9n9n_connected"])

    def test_get_config_includes_available_actions_and_buttons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, _, _ = _make_backend(Path(tmp))
            cfg = backend.get_config()

            self.assertEqual(cfg["voice_mode"], "hold_to_talk")
            self.assertEqual(
                cfg["available_actions"],
                sorted(
                    [
                        *ACTION_MAP.keys(),
                        "switch_mic",
                        "none",
                        "open_palette",
                        "voice_skill",
                        "macro:usage",
                        "macro:compact",
                        "macro:clear",
                    ]
                ),
            )
            self.assertEqual(
                cfg["available_buttons"],
                sorted([*BUTTON_KEYCODES.keys(), "back"]),
            )

    def test_update_config_saves_json_writes_env_and_restarts_services(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, config_path, env_path = _make_backend(Path(tmp))
            result = backend.update_config(
                {
                    "mac": "AA:BB:CC:DD:EE:FF",
                    "gain_db": 6,
                    "keep_alive_s": 15,
                    "frame_timeout_s": 5,
                    "voice_mode": "toggle",
                    "auto_reopen": True,
                    "max_recording_s": 120,
                    "long_press_threshold_s": 0.8,
                }
            )

            self.assertTrue(result["ok"])
            self.assertEqual(
                result["restarted"],
                {"atvvoice.service": True, "g9n9n-remote.service": True},
            )

            saved = load_config(config_path)
            self.assertEqual(saved.mac, "AA:BB:CC:DD:EE:FF")
            self.assertEqual(saved.gain_db, 6)
            self.assertEqual(saved.voice_mode, "toggle")
            self.assertTrue(saved.auto_reopen)
            self.assertEqual(saved.max_recording_s, 120)

            env_text = env_path.read_text(encoding="utf-8")
            self.assertIn("G9N9N_MAC=AA:BB:CC:DD:EE:FF", env_text)
            self.assertIn("G9N9N_GAIN=6", env_text)

            self.assertIn(
                ("systemctl", "--user", "restart", "atvvoice.service"),
                runner.calls,
            )
            self.assertIn(
                ("systemctl", "--user", "restart", "g9n9n-remote.service"),
                runner.calls,
            )

    def test_switch_mic_toggles_when_node_id_is_none_and_sets_when_given(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, _, _ = _make_backend(Path(tmp))

            toggled = backend.switch_mic()
            self.assertTrue(toggled["ok"])
            self.assertEqual(toggled["active"]["node_id"], 63)
            self.assertIn(("wpctl", "set-default", "63"), runner.calls)
            self.assertIn(
                ("notify-send", "G9N9N Mic Switcher", "Active mic: Chromecast Remote"),
                runner.calls,
            )

            runner.calls.clear()
            explicit = backend.switch_mic(node_id=47)
            self.assertTrue(explicit["ok"])
            self.assertEqual(explicit["node_id"], 47)
            self.assertEqual(
                runner.calls,
                [
                    ("wpctl", "set-default", "47"),
                    ("notify-send", "G9N9N Mic Switcher", "Active mic: node 47"),
                ],
            )

    def test_restart_service_validates_service_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, _, _ = _make_backend(Path(tmp))
            res = backend.restart_service("atvvoice.service")
            self.assertTrue(res["ok"])
            self.assertIn(
                ("systemctl", "--user", "restart", "atvvoice.service"),
                runner.calls,
            )
            with self.assertRaises(ValueError):
                backend.restart_service("ssh.service")

    def test_get_logs_runs_journalctl_and_validates_service(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, _, _ = _make_backend(Path(tmp))
            runner.set_result(
                [
                    "journalctl",
                    "--user",
                    "-u",
                    "g9n9n-remote.service",
                    "-n",
                    "25",
                    "--no-pager",
                    "-o",
                    "short-iso",
                ],
                stdout="2026-12-19T00:00:00+0800 g9n9n-remote: started\n",
            )
            res = backend.get_logs("g9n9n-remote.service", lines=25)
            self.assertTrue(res["ok"])
            self.assertIn("g9n9n-remote: started", res["logs"])

            with self.assertRaises(ValueError):
                backend.get_logs("invalid.service")

    def test_list_skills_returns_discovered_and_filters_by_query(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skills = [
                DiscoveredCommand(
                    id="claude:/tdd",
                    label="/tdd",
                    command="tdd",
                    prefix="/",
                    source="claude",
                    description="Test driven development",
                    aliases=("tee dee dee",),
                ),
                DiscoveredCommand(
                    id="codex:$grill-me",
                    label="$grill-me",
                    command="grill-me",
                    prefix="$",
                    source="codex",
                    description="Stress test design",
                    aliases=("grill me",),
                ),
            ]
            backend, _, _, _ = _make_backend(Path(tmp), skills=skills)

            all_res = backend.list_skills()
            self.assertEqual(all_res["total"], 2)
            self.assertEqual([s["id"] for s in all_res["skills"]], ["claude:/tdd", "codex:$grill-me"])

            filtered = backend.list_skills("grill me")
            self.assertEqual(filtered["total"], 1)
            self.assertEqual(filtered["skills"][0]["id"], "codex:$grill-me")
            self.assertEqual(filtered["skills"][0]["prefix"], "$")

    def test_macros_crud_persists_to_config_and_syncs_palette(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            palette = PaletteController(config=AppConfig(), discovered_commands=[])
            backend, _, config_path, _ = _make_backend(Path(tmp), palette=palette)

            initial = backend.get_macros()
            self.assertEqual([m["id"] for m in initial["macros"]], ["usage", "compact", "clear"])

            upserted = backend.upsert_macro(
                {
                    "id": "grill-me",
                    "label": "Grill Me",
                    "command": "grill-me",
                    "prefix": "$",
                    "auto_enter": False,
                    "pinned": True,
                    "aliases": ["grill me"],
                    "source": "codex",
                }
            )
            self.assertTrue(upserted["ok"])
            self.assertEqual(upserted["macro"]["id"], "grill-me")
            self.assertIn("grill-me", [m.id for m in load_config(config_path).macros])

            # Synced to PaletteController and available_actions
            snap = palette.snapshot()
            self.assertIn("grill-me", [item["id"] for item in snap["items"]])
            self.assertIn("macro:grill-me", backend.get_config()["available_actions"])

            # Partial update (toggle pinned off)
            toggled = backend.upsert_macro({"id": "grill-me", "pinned": False})
            self.assertFalse(toggled["macro"]["pinned"])
            self.assertNotIn("grill-me", [item["id"] for item in palette.snapshot()["items"]])

            # Delete macro
            deleted = backend.delete_macro("grill-me")
            self.assertTrue(deleted["ok"])
            self.assertEqual(deleted["deleted_id"], "grill-me")
            self.assertNotIn("grill-me", [m.id for m in load_config(config_path).macros])
            with self.assertRaises(ValueError):
                backend.delete_macro("grill-me")

    def test_sync_hex_vocabulary_invokes_hex_cli_and_returns_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeCommandRunner()
            runner.set_result(
                ["/home/user/.local/bin/hex", "vocabulary", "list"],
                stdout="usage\ncompact\n",
            )
            backend, _, _, _ = _make_backend(Path(tmp), runner=runner)
            backend.upsert_macro(
                {
                    "id": "grill-me",
                    "label": "Grill Me",
                    "command": "grill-me",
                    "prefix": "$",
                    "pinned": True,
                    "aliases": ["grill me"],
                    "source": "codex",
                }
            )

            res = backend.sync_hex_vocabulary()
            self.assertTrue(res["ok"])
            self.assertEqual(sorted(res["added"]), ["clear", "grill-me"])
            self.assertEqual(sorted(res["skipped"]), ["compact", "usage"])
            self.assertEqual(res["errors"], [])
            self.assertIn(
                ("/home/user/.local/bin/hex", "vocabulary", "add", "--sounds-like", "grill me", "grill-me"),
                runner.calls,
            )


class TestWebUIHttpApi(unittest.TestCase):
    def test_get_root_serves_control_center_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, _, _ = _make_backend(Path(tmp))
            status, content_type, body = handle_request(backend, "GET", "/")
            self.assertEqual(status, 200)
            self.assertIn("text/html", content_type)
            html = body.decode("utf-8")
            self.assertIn("G9N9N Control Center", html)
            self.assertNotIn("innerHTML", html)
            self.assertIn("setupBanner", html)
            self.assertIn("/api/status", html)
            self.assertIn("/api/config", html)
            self.assertIn("/api/mic/switch", html)
            self.assertIn("/api/service/restart", html)
            self.assertIn("/api/logs", html)
            self.assertIn("/api/skills", html)
            self.assertIn("/api/macros", html)
            self.assertIn("/api/palette", html)
            self.assertIn("/api/palette/action", html)
            self.assertIn("/api/hex/vocabulary/sync", html)

    def test_api_status_and_config_get(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, _, _ = _make_backend(Path(tmp))

            status_code, ctype, raw = handle_request(backend, "GET", "/api/status")
            self.assertEqual(status_code, 200)
            self.assertEqual(ctype, "application/json")
            data = json.loads(raw)
            self.assertEqual(len(data["sources"]), 2)
            self.assertEqual(data["services"]["atvvoice.service"], "active")

            status_code, ctype, raw = handle_request(backend, "GET", "/api/config")
            self.assertEqual(status_code, 200)
            cfg = json.loads(raw)
            self.assertEqual(cfg["voice_mode"], "hold_to_talk")
            self.assertIn("available_actions", cfg)
            self.assertIn("available_buttons", cfg)

    def test_api_config_post_persists_and_rejects_invalid_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, config_path, env_path = _make_backend(Path(tmp))
            json_headers = {"Content-Type": "application/json"}

            payload = json.dumps({"gain_db": 20, "voice_mode": "toggle", "auto_reopen": True})
            status_code, _, raw = handle_request(
                backend, "POST", "/api/config", payload, headers=json_headers
            )
            self.assertEqual(status_code, 200)
            body = json.loads(raw)
            self.assertTrue(body["ok"])
            self.assertEqual(load_config(config_path).gain_db, 20)
            self.assertIn("G9N9N_GAIN=20", env_path.read_text(encoding="utf-8"))
            self.assertIn(
                ("systemctl", "--user", "restart", "atvvoice.service"),
                runner.calls,
            )

            bad_status, _, bad_raw = handle_request(
                backend,
                "POST",
                "/api/config",
                json.dumps({"voice_mode": "invalid"}),
                headers=json_headers,
            )
            self.assertEqual(bad_status, 400)
            self.assertIn("error", json.loads(bad_raw))

            malformed_status, _, _ = handle_request(
                backend, "POST", "/api/config", "{not-json", headers=json_headers
            )
            self.assertEqual(malformed_status, 400)

    def test_api_mic_switch_toggle_and_explicit_node(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, _, _ = _make_backend(Path(tmp))
            json_headers = {"Content-Type": "application/json"}

            status_code, _, raw = handle_request(
                backend, "POST", "/api/mic/switch", "", headers=json_headers
            )
            self.assertEqual(status_code, 200)
            self.assertEqual(json.loads(raw)["active"]["node_id"], 63)

            status_code, _, raw = handle_request(
                backend,
                "POST",
                "/api/mic/switch",
                json.dumps({"node_id": 47}),
                headers=json_headers,
            )
            self.assertEqual(status_code, 200)
            self.assertEqual(json.loads(raw)["node_id"], 47)

            bad_status, _, _ = handle_request(
                backend,
                "POST",
                "/api/mic/switch",
                json.dumps({"node_id": "abc"}),
                headers=json_headers,
            )
            self.assertEqual(bad_status, 400)

    def test_api_service_restart_and_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, _, _ = _make_backend(Path(tmp))
            json_headers = {"Content-Type": "application/json"}
            runner.set_result(
                [
                    "journalctl",
                    "--user",
                    "-u",
                    "atvvoice.service",
                    "-n",
                    "30",
                    "--no-pager",
                    "-o",
                    "short-iso",
                ],
                stdout="log line 1\n",
            )

            status_code, _, raw = handle_request(
                backend,
                "POST",
                "/api/service/restart",
                json.dumps({"service": "g9n9n-remote.service"}),
                headers=json_headers,
            )
            self.assertEqual(status_code, 200)
            self.assertTrue(json.loads(raw)["ok"])

            bad_svc, _, _ = handle_request(
                backend,
                "POST",
                "/api/service/restart",
                json.dumps({"service": "unknown.service"}),
                headers=json_headers,
            )
            self.assertEqual(bad_svc, 400)

            logs_code, _, logs_raw = handle_request(
                backend, "GET", "/api/logs?service=atvvoice.service&lines=30"
            )
            self.assertEqual(logs_code, 200)
            self.assertEqual(json.loads(logs_raw)["logs"], "log line 1\n")

            missing_svc, _, _ = handle_request(backend, "GET", "/api/logs")
            self.assertEqual(missing_svc, 400)

            bad_lines, _, _ = handle_request(
                backend, "GET", "/api/logs?service=atvvoice.service&lines=abc"
            )
            self.assertEqual(bad_lines, 400)

    def test_unknown_route_and_method_not_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, _, _ = _make_backend(Path(tmp))
            not_found, _, _ = handle_request(backend, "GET", "/api/nope")
            self.assertEqual(not_found, 404)

            method_not_allowed, _, _ = handle_request(backend, "POST", "/api/status")
            self.assertEqual(method_not_allowed, 405)

    def test_control_center_server_serves_loopback_http(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, _, _ = _make_backend(Path(tmp))
            server = ControlCenterServer(backend=backend, host="127.0.0.1", port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"{server.url}/api/status", timeout=2.0) as resp:
                    self.assertEqual(resp.status, 200)
                    data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(data["services"]["atvvoice.service"], "active")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)

    def test_post_endpoints_enforce_content_type_and_origin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, _, _ = _make_backend(Path(tmp))

            for route, payload in (
                ("/api/config", json.dumps({"gain_db": 5})),
                ("/api/mic/switch", "{}"),
                ("/api/service/restart", json.dumps({"service": "atvvoice.service"})),
                (
                    "/api/macros",
                    json.dumps(
                        {
                            "id": "custom-test",
                            "label": "Custom",
                            "command": "custom",
                            "prefix": "/",
                        }
                    ),
                ),
                ("/api/palette/action", json.dumps({"action": "open"})),
                ("/api/hex/vocabulary/sync", "{}"),
            ):
                with self.subTest(route=route):
                    # Missing Content-Type -> 415
                    code, _, raw = handle_request(backend, "POST", route, payload)
                    self.assertEqual(code, 415)
                    self.assertIn("error", json.loads(raw))

                    # Wrong Content-Type -> 415
                    code, _, _ = handle_request(
                        backend,
                        "POST",
                        route,
                        payload,
                        headers={"Content-Type": "text/plain"},
                    )
                    self.assertEqual(code, 415)

                    # Evil Origin -> 403
                    code, _, raw = handle_request(
                        backend,
                        "POST",
                        route,
                        payload,
                        headers={
                            "Content-Type": "application/json",
                            "Origin": "https://evil.example",
                        },
                    )
                    self.assertEqual(code, 403)
                    self.assertIn("error", json.loads(raw))

                    # Allowed loopback Origins -> 200
                    for origin in ("http://127.0.0.1:8765", "http://localhost:3000", "http://localhost"):
                        code, _, _ = handle_request(
                            backend,
                            "POST",
                            route,
                            payload,
                            headers={
                                "Content-Type": "application/json; charset=utf-8",
                                "Origin": origin,
                            },
                        )
                        self.assertEqual(code, 200)

    def test_get_config_handles_corrupted_config_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, config_path, _ = _make_backend(Path(tmp))
            config_path.write_text("{invalid json", encoding="utf-8")

            code, ctype, raw = handle_request(backend, "GET", "/api/config")
            self.assertEqual(code, 500)
            self.assertEqual(ctype, "application/json")
            self.assertIn("error", json.loads(raw))

    def test_server_rejects_invalid_and_oversized_content_length(self) -> None:
        import http.client

        with tempfile.TemporaryDirectory() as tmp:
            backend, _, _, _ = _make_backend(Path(tmp))
            server = ControlCenterServer(backend=backend, host="127.0.0.1", port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            host, port = server.server_address[:2]
            try:
                for bad_len, expected_status in (
                    ("abc", 400),
                    ("-5", 400),
                    (str(1_048_577), 413),
                ):
                    conn = http.client.HTTPConnection(host, port, timeout=2.0)
                    try:
                        conn.putrequest("POST", "/api/mic/switch")
                        conn.putheader("Content-Type", "application/json")
                        conn.putheader("Content-Length", bad_len)
                        conn.endheaders()
                        resp = conn.getresponse()
                        self.assertEqual(resp.status, expected_status)
                        body = json.loads(resp.read().decode("utf-8"))
                        self.assertIn("error", body)
                    finally:
                        conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2.0)

    def test_api_skills_get_and_search(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skills = [
                DiscoveredCommand(
                    id="claude:/review",
                    label="/review",
                    command="review",
                    prefix="/",
                    source="claude",
                    description="Review PR",
                ),
                DiscoveredCommand(
                    id="codex:$tdd",
                    label="$tdd",
                    command="tdd",
                    prefix="$",
                    source="codex",
                    description="Run TDD loop",
                ),
            ]
            backend, _, _, _ = _make_backend(Path(tmp), skills=skills)

            code, ctype, raw = handle_request(backend, "GET", "/api/skills")
            self.assertEqual(code, 200)
            self.assertEqual(ctype, "application/json")
            self.assertEqual(json.loads(raw)["total"], 2)

            code, _, raw = handle_request(backend, "GET", "/api/skills?q=tdd")
            self.assertEqual(code, 200)
            data = json.loads(raw)
            self.assertEqual(data["total"], 1)
            self.assertEqual(data["skills"][0]["id"], "codex:$tdd")

    def test_api_macros_get_upsert_toggle_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, _, config_path, _ = _make_backend(Path(tmp))
            headers = {"Content-Type": "application/json"}

            code, _, raw = handle_request(backend, "GET", "/api/macros")
            self.assertEqual(code, 200)
            self.assertEqual(len(json.loads(raw)["macros"]), 3)

            # Import/upsert new macro
            code, _, raw = handle_request(
                backend,
                "POST",
                "/api/macros",
                json.dumps(
                    {
                        "id": "codex:$tdd",
                        "label": "$tdd",
                        "command": "tdd",
                        "prefix": "$",
                        "auto_enter": True,
                        "pinned": True,
                        "aliases": ["tee dee dee"],
                        "source": "codex",
                    }
                ),
                headers=headers,
            )
            self.assertEqual(code, 200)
            self.assertTrue(json.loads(raw)["ok"])
            self.assertIn("codex:$tdd", [m.id for m in load_config(config_path).macros])

            # Bind macro to remote button via /api/config
            code, _, _ = handle_request(
                backend,
                "POST",
                "/api/config",
                json.dumps({"button_mappings": {"youtube": "macro:codex:$tdd", "netflix": "open_palette"}}),
                headers=headers,
            )
            self.assertEqual(code, 200)
            saved = load_config(config_path)
            self.assertEqual(saved.button_mappings["youtube"], "macro:codex:$tdd")
            self.assertEqual(saved.button_mappings["netflix"], "open_palette")

            # Delete macro
            code, _, raw = handle_request(
                backend,
                "POST",
                "/api/macros",
                json.dumps({"action": "delete", "id": "codex:$tdd"}),
                headers=headers,
            )
            self.assertEqual(code, 200)
            self.assertNotIn("codex:$tdd", [m.id for m in load_config(config_path).macros])

            # Invalid delete -> 400
            bad_code, _, _ = handle_request(
                backend,
                "POST",
                "/api/macros",
                json.dumps({"action": "delete", "id": "missing-id"}),
                headers=headers,
            )
            self.assertEqual(bad_code, 400)

    def test_api_palette_get_and_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skills = [
                DiscoveredCommand(
                    id="codex:$grill-me",
                    label="$grill-me",
                    command="grill-me",
                    prefix="$",
                    source="codex",
                    description="Grill design",
                )
            ]
            palette = PaletteController(config=AppConfig(), discovered_commands=skills)
            backend, _, _, _ = _make_backend(Path(tmp), palette=palette, skills=skills)
            headers = {"Content-Type": "application/json"}

            code, _, raw = handle_request(backend, "GET", "/api/palette")
            self.assertEqual(code, 200)
            snap = json.loads(raw)
            self.assertFalse(snap["is_open"])
            self.assertEqual(snap["active_tab"], "pinned")

            for payload, check in (
                ({"action": "open"}, lambda s: s["is_open"] is True and s["active_tab"] == "pinned"),
                ({"action": "move_down"}, lambda s: s["selected_index"] == 1),
                ({"action": "move_up"}, lambda s: s["selected_index"] == 0),
                ({"action": "next_tab"}, lambda s: s["active_tab"] == "recent"),
                ({"action": "prev_tab"}, lambda s: s["active_tab"] == "pinned"),
                ({"action": "set_tab", "tab": "all"}, lambda s: s["active_tab"] == "all"),
                ({"action": "set_query", "query": "grill"}, lambda s: len(s["items"]) == 1 and s["items"][0]["id"] == "codex:$grill-me"),
                ({"action": "confirm"}, lambda s: s["is_open"] is False),
                ({"action": "toggle"}, lambda s: s["is_open"] is True),
                ({"action": "close"}, lambda s: s["is_open"] is False),
            ):
                code, _, raw = handle_request(
                    backend,
                    "POST",
                    "/api/palette/action",
                    json.dumps(payload),
                    headers=headers,
                )
                self.assertEqual(code, 200, f"failed on {payload}")
                self.assertTrue(check(json.loads(raw)), f"check failed on {payload}: {raw}")

            # Tab-only payload also switches tab
            code, _, raw = handle_request(
                backend,
                "POST",
                "/api/palette/action",
                json.dumps({"tab": "recent"}),
                headers=headers,
            )
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(raw)["active_tab"], "recent")

            # Invalid action -> 400
            bad_code, _, _ = handle_request(
                backend,
                "POST",
                "/api/palette/action",
                json.dumps({"action": "bogus"}),
                headers=headers,
            )
            self.assertEqual(bad_code, 400)

    def test_api_hex_vocabulary_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runner = FakeCommandRunner()
            runner.set_result(
                ["/home/user/.local/bin/hex", "vocabulary", "list"],
                stdout="usage\n",
            )
            backend, _, _, _ = _make_backend(Path(tmp), runner=runner)
            headers = {"Content-Type": "application/json"}

            code, _, raw = handle_request(
                backend,
                "POST",
                "/api/hex/vocabulary/sync",
                "{}",
                headers=headers,
            )
            self.assertEqual(code, 200)
            data = json.loads(raw)
            self.assertTrue(data["ok"])
            self.assertEqual(data["skipped"], ["usage"])
            self.assertEqual(sorted(data["added"]), ["clear", "compact"])
            self.assertEqual(data["errors"], [])

    def test_palette_action_confirm_persists_mru_to_config_and_syncs_state_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            runner = FakeCommandRunner()
            sink_events: list[tuple[int, int]] = []

            class DummySink:
                def write_key(self, code: int, value: int) -> None:
                    sink_events.append((code, value))

                def syn(self) -> None:
                    pass

            macro_runner = CommandMacroRunner(runner=runner, sink=DummySink())
            config_path = tmp_dir / "config.json"
            env_path = tmp_dir / "atvvoice" / "env"
            state_path = tmp_dir / "palette_state.json"

            backend = ControlBackend(
                runner=runner,
                config_path=config_path,
                env_path=env_path,
                macro_runner=macro_runner,
                palette_state_path=state_path,
                skill_discoverer=lambda: [],
            )

            # Daemon-side controller writes state to disk
            daemon_palette = PaletteController(
                config=load_config(config_path),
                discovered_commands=[],
                state_path=state_path,
            )
            daemon_palette.open()

            # Backend sees daemon's open state via get_palette()
            snap = backend.get_palette()
            self.assertTrue(snap["is_open"])

            # Confirm item 0 ('usage') from Web UI backend -> persists MRU to config.json
            after = backend.palette_action("confirm")
            self.assertFalse(after["is_open"])
            self.assertEqual(load_config(config_path).recent_macro_ids[0], "usage")
            self.assertIn(("wl-copy", "--", "/usage"), runner.calls)

    def test_upsert_and_delete_macro_restart_remote_daemon(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, _, _ = _make_backend(Path(tmp))
            backend.upsert_macro(
                {
                    "id": "review",
                    "label": "/review",
                    "command": "review",
                    "prefix": "/",
                }
            )
            self.assertIn(
                ("systemctl", "--user", "restart", "g9n9n-remote.service"),
                runner.calls,
            )

            runner.calls.clear()
            backend.delete_macro("review")
            self.assertIn(
                ("systemctl", "--user", "restart", "g9n9n-remote.service"),
                runner.calls,
            )

    def test_api_skills_refresh_rescans_and_restarts_daemon(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend, runner, _, _ = _make_backend(Path(tmp))
            status, content_type, raw = handle_request(
                backend,
                "POST",
                "/api/skills/refresh",
                headers={
                    "Content-Type": "application/json",
                    "Origin": "http://127.0.0.1:8765",
                },
                body=b'{"query": "usage"}',
            )
            self.assertEqual(status, 200)
            self.assertEqual(content_type, "application/json")
            payload = json.loads(raw.decode("utf-8"))
            self.assertTrue(payload["ok"])
            self.assertTrue(payload["restarted"])
            self.assertEqual(payload["skills"][0]["command"], "usage")
            self.assertIn(
                ("systemctl", "--user", "restart", "g9n9n-remote.service"),
                runner.calls,
            )


if __name__ == "__main__":
    unittest.main()
