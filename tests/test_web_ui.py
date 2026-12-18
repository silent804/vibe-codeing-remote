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

from g9n9n_remote.config import AppConfig, load_config
from g9n9n_remote.control_backend import ControlBackend
from g9n9n_remote.discovery import InputDeviceInfo
from g9n9n_remote.mapper import ACTION_MAP, BUTTON_KEYCODES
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
    backend = ControlBackend(
        runner=fake_runner,
        config_path=config_path,
        env_path=env_path,
        device_lister=lambda: device_list,
        hex_finder=lambda: hex_path,
        atvvoice_finder=lambda: atvvoice_path,
        uinput_path=str(tmp_dir),  # writable directory in temp space
    )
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
                sorted([*ACTION_MAP.keys(), "switch_mic", "none"]),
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


if __name__ == "__main__":
    unittest.main()
