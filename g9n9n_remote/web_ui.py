"""Local HTTP server and single-page Control Center Web UI."""

from __future__ import annotations

from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

from g9n9n_remote.control_backend import ControlBackend
from g9n9n_remote.mic_switcher import MicSwitcherError
from g9n9n_remote.system import SubprocessCommandRunner

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_CONTENT_LENGTH = 1_048_576
_ALLOWED_ORIGIN_RE = re.compile(r"^http://(?:127\.0\.0\.1|localhost)(?::\d{1,5})?$")

_KNOWN_PATHS = frozenset(
    {
        "/",
        "/api/status",
        "/api/config",
        "/api/mic/switch",
        "/api/service/restart",
        "/api/logs",
    }
)

_HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>G9N9N Control Center</title>
  <style>
    :root {
      --bg: #0f172a;
      --card: #1e293b;
      --border: #334155;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-hover: #0ea5e9;
      --ok: #22c55e;
      --warn: #f59e0b;
      --err: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    header {
      border-bottom: 1px solid var(--border);
      padding: 1rem 1.5rem;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      background: #111c33;
    }
    header h1 { margin: 0; font-size: 1.25rem; }
    .badges { display: flex; flex-wrap: wrap; gap: 0.5rem; }
    .badge {
      padding: 0.25rem 0.65rem;
      border-radius: 999px;
      font-size: 0.8rem;
      font-weight: 600;
      background: var(--card);
      border: 1px solid var(--border);
    }
    .badge.ok { border-color: var(--ok); color: var(--ok); }
    .badge.err { border-color: var(--err); color: var(--err); }
    main {
      max-width: 1100px;
      margin: 1.5rem auto;
      padding: 0 1rem 2rem;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 1rem;
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 1.1rem 1.25rem;
    }
    .card.wide { grid-column: 1 / -1; }
    .card h2 {
      margin: 0 0 0.9rem;
      font-size: 1.05rem;
      color: var(--accent);
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    label {
      display: block;
      font-size: 0.85rem;
      color: var(--muted);
      margin-bottom: 0.25rem;
    }
    input[type="text"], input[type="number"], select {
      width: 100%;
      padding: 0.45rem 0.6rem;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: #0f172a;
      color: var(--text);
      font-size: 0.9rem;
      margin-bottom: 0.75rem;
    }
    .row-check {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      margin: 0.5rem 0 0.9rem;
      font-size: 0.9rem;
    }
    button {
      cursor: pointer;
      border: none;
      border-radius: 6px;
      padding: 0.5rem 0.9rem;
      font-size: 0.88rem;
      font-weight: 600;
      background: var(--accent);
      color: #082f49;
    }
    button:hover { background: var(--accent-hover); }
    button.secondary {
      background: #334155;
      color: var(--text);
    }
    button.secondary:hover { background: #475569; }
    .source-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      padding: 0.5rem 0.65rem;
      border: 1px solid var(--border);
      border-radius: 6px;
      margin-bottom: 0.5rem;
      background: #0f172a;
    }
    .source-item.active { border-color: var(--ok); }
    .mappings-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
      gap: 0.65rem;
    }
    .toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
      align-items: center;
      margin-bottom: 0.75rem;
    }
    pre {
      background: #020617;
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 0.75rem;
      overflow-x: auto;
      max-height: 280px;
      font-size: 0.8rem;
      margin: 0;
      white-space: pre-wrap;
    }
    #toast {
      position: fixed;
      bottom: 1rem;
      right: 1rem;
      padding: 0.65rem 1rem;
      border-radius: 8px;
      background: #0f172a;
      border: 1px solid var(--accent);
      display: none;
      font-size: 0.9rem;
    }
  </style>
</head>
<body>
  <header>
    <h1>G9N9N Control Center</h1>
    <div class="badges" id="statusBadges"></div>
  </header>

  <main>
    <section class="card wide" id="setupBanner" style="display:none; border-color: var(--warn);">
      <h2 style="color: var(--warn);">First-Run Setup Required</h2>
      <p style="margin:0;">
        <strong>ATVVoice</strong> was not found on this machine. Run
        <code>./scripts/install-atvvoice.sh</code> (or install <code>atvvoice</code> into
        <code>~/.local/bin/atvvoice</code>), then restart <code>atvvoice.service</code>.
      </p>
    </section>

    <section class="card">
      <h2>
        PipeWire Mic Switcher
        <button type="button" id="toggleMicBtn">Switch Mic</button>
      </h2>
      <div id="micSources">Loading sources...</div>
    </section>

    <section class="card">
      <h2>ATVVoice Audio &amp; BLE</h2>
      <label for="mac">Remote Bluetooth MAC (optional)</label>
      <input id="mac" type="text" placeholder="Auto-discover if empty" />
      <label for="gain_db">Gain (dB)</label>
      <input id="gain_db" type="number" step="1" />
      <label for="keep_alive_s">Keep-Alive (s)</label>
      <input id="keep_alive_s" type="number" min="0" step="1" />
      <label for="frame_timeout_s">Frame Timeout (s)</label>
      <input id="frame_timeout_s" type="number" min="0" step="1" />
    </section>

    <section class="card">
      <h2>Voice Mode &amp; Dictation</h2>
      <label for="voice_mode">Voice Mode</label>
      <select id="voice_mode">
        <option value="hold_to_talk">Hold-to-Talk</option>
        <option value="toggle">Toggle</option>
      </select>
      <div class="row-check">
        <input id="auto_reopen" type="checkbox" />
        <label for="auto_reopen" style="margin:0;color:var(--text);">Auto-Reopen on 60s stream limit</label>
      </div>
      <label for="max_recording_s">Max Recording Duration (s, 0 = unlimited)</label>
      <input id="max_recording_s" type="number" min="0" step="1" />
      <label for="hex_mode">Hex Trigger Mode</label>
      <select id="hex_mode">
        <option value="auto">Auto</option>
        <option value="cli">Hex CLI</option>
        <option value="hotkey">Global Hotkey</option>
      </select>
      <label for="hex_hotkey">Hex Hotkey</label>
      <input id="hex_hotkey" type="text" />
    </section>

    <section class="card wide">
      <h2>
        Button Mappings &amp; Long Press
        <button type="button" id="saveConfigBtn">Save &amp; Apply Settings</button>
      </h2>
      <div style="max-width:260px;">
        <label for="long_press_threshold_s">Back Long-Press Threshold (s)</label>
        <input id="long_press_threshold_s" type="number" min="0.1" step="0.1" />
      </div>
      <div class="mappings-grid" id="mappingsGrid"></div>
    </section>

    <section class="card wide">
      <h2>Diagnostics &amp; Service Logs</h2>
      <div class="toolbar">
        <button type="button" class="secondary" id="restartAtvvoiceBtn">Restart ATVVoice</button>
        <button type="button" class="secondary" id="restartMapperBtn">Restart Key Mapper</button>
        <select id="logService" style="width:auto;margin:0;">
          <option value="g9n9n-remote.service">g9n9n-remote.service</option>
          <option value="atvvoice.service">atvvoice.service</option>
        </select>
        <input id="logLines" type="number" value="50" min="1" max="500" style="width:90px;margin:0;" />
        <button type="button" id="refreshLogsBtn">Refresh Logs</button>
      </div>
      <pre id="logsOutput">Click "Refresh Logs" to load journalctl output.</pre>
    </section>
  </main>

  <div id="toast"></div>

  <script>
    let currentConfig = null;

    function notify(msg, isError = false) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.style.borderColor = isError ? "var(--err)" : "var(--accent)";
      el.style.display = "block";
      clearTimeout(el._timer);
      el._timer = setTimeout(() => { el.style.display = "none"; }, 3500);
    }

    async function api(path, options = {}) {
      const res = await fetch(path, options);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
      return data;
    }

    function renderBadges(status) {
      const services = status.services || {};
      const badges = [
        ["G9N9N", Boolean(status.g9n9n_connected)],
        ["ATVVoice Binary", Boolean(status.atvvoice_installed)],
        ["ATVVoice: " + (services["atvvoice.service"] || "unknown"), services["atvvoice.service"] === "active"],
        ["Key Mapper: " + (services["g9n9n-remote.service"] || "unknown"), services["g9n9n-remote.service"] === "active"],
        ["Hex", Boolean(status.hex_installed)],
        ["/dev/uinput", Boolean(status.uinput_writable)],
      ];
      const container = document.getElementById("statusBadges");
      const nodes = badges.map(([label, ok]) => {
        const span = document.createElement("span");
        span.className = "badge " + (ok ? "ok" : "err");
        span.textContent = label;
        return span;
      });
      container.replaceChildren(...nodes);
    }

    function renderSources(status) {
      const container = document.getElementById("micSources");
      if (status.sources_error) {
        container.textContent = status.sources_error;
        return;
      }
      if (!status.sources || !status.sources.length) {
        container.textContent = "No PipeWire audio sources found.";
        return;
      }
      const nodes = status.sources.map(src => {
        const item = document.createElement("div");
        item.className = "source-item" + (src.is_default ? " active" : "");

        const label = document.createElement("span");
        if (src.is_default) {
          label.appendChild(document.createTextNode("● "));
        }
        label.appendChild(document.createTextNode(String(src.name) + " "));

        const nodeTag = document.createElement("small");
        nodeTag.style.color = "var(--muted)";
        nodeTag.textContent = "(#" + String(src.node_id) + ")";
        label.appendChild(nodeTag);

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "secondary";
        btn.textContent = "Set Default";
        btn.addEventListener("click", () => switchMic(src.node_id));

        item.appendChild(label);
        item.appendChild(btn);
        return item;
      });
      container.replaceChildren(...nodes);
    }

    async function loadStatus() {
      try {
        const status = await api("/api/status");
        document.getElementById("setupBanner").style.display = status.atvvoice_installed ? "none" : "block";
        renderBadges(status);
        renderSources(status);
      } catch (err) {
        notify("Status error: " + err.message, true);
      }
    }

    function renderMappings(cfg) {
      const grid = document.getElementById("mappingsGrid");
      const actions = cfg.available_actions || [];
      const mappings = cfg.button_mappings || {};
      const buttons = Object.keys(mappings);
      const nodes = buttons.map(btn => {
        const current = mappings[btn];
        const opts = Array.from(new Set([...actions, current])).sort();

        const wrapper = document.createElement("div");
        const label = document.createElement("label");
        const selectId = "map_" + btn;
        label.htmlFor = selectId;
        label.textContent = btn;

        const select = document.createElement("select");
        select.id = selectId;
        select.dataset.btn = btn;

        for (const act of opts) {
          const option = document.createElement("option");
          option.value = act;
          option.textContent = act;
          if (act === current) {
            option.selected = true;
          }
          select.appendChild(option);
        }

        wrapper.appendChild(label);
        wrapper.appendChild(select);
        return wrapper;
      });
      grid.replaceChildren(...nodes);
    }

    async function loadConfig() {
      try {
        const cfg = await api("/api/config");
        currentConfig = cfg;
        for (const key of ["mac", "gain_db", "keep_alive_s", "frame_timeout_s", "voice_mode", "max_recording_s", "hex_mode", "hex_hotkey", "long_press_threshold_s"]) {
          document.getElementById(key).value = cfg[key];
        }
        document.getElementById("auto_reopen").checked = Boolean(cfg.auto_reopen);
        renderMappings(cfg);
      } catch (err) {
        notify("Config error: " + err.message, true);
      }
    }

    async function saveConfig() {
      try {
        const mappings = {};
        document.querySelectorAll("#mappingsGrid select[data-btn]").forEach(sel => {
          mappings[sel.dataset.btn] = sel.value;
        });
        const payload = {
          mac: document.getElementById("mac").value.trim(),
          gain_db: parseInt(document.getElementById("gain_db").value, 10),
          keep_alive_s: parseInt(document.getElementById("keep_alive_s").value, 10),
          frame_timeout_s: parseInt(document.getElementById("frame_timeout_s").value, 10),
          voice_mode: document.getElementById("voice_mode").value,
          auto_reopen: document.getElementById("auto_reopen").checked,
          max_recording_s: parseInt(document.getElementById("max_recording_s").value, 10),
          hex_mode: document.getElementById("hex_mode").value,
          hex_hotkey: document.getElementById("hex_hotkey").value.trim(),
          long_press_threshold_s: parseFloat(document.getElementById("long_press_threshold_s").value),
          button_mappings: mappings,
        };
        await api("/api/config", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(payload),
        });
        notify("Settings saved and services restarted.");
        await loadStatus();
      } catch (err) {
        notify("Save failed: " + err.message, true);
      }
    }

    async function switchMic(nodeId = null) {
      try {
        const body = nodeId === null ? {} : { node_id: nodeId };
        await api("/api/mic/switch", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(body),
        });
        notify("Active microphone updated.");
        await loadStatus();
      } catch (err) {
        notify("Mic switch failed: " + err.message, true);
      }
    }

    async function restartService(service) {
      try {
        await api("/api/service/restart", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ service }),
        });
        notify("Restarted " + service);
        await loadStatus();
      } catch (err) {
        notify("Restart failed: " + err.message, true);
      }
    }

    async function loadLogs() {
      try {
        const svc = document.getElementById("logService").value;
        const lines = document.getElementById("logLines").value || 50;
        const res = await api(`/api/logs?service=${encodeURIComponent(svc)}&lines=${encodeURIComponent(lines)}`);
        document.getElementById("logsOutput").textContent = res.logs || "(empty)";
      } catch (err) {
        notify("Logs error: " + err.message, true);
      }
    }

    document.getElementById("toggleMicBtn").addEventListener("click", () => switchMic(null));
    document.getElementById("saveConfigBtn").addEventListener("click", saveConfig);
    document.getElementById("restartAtvvoiceBtn").addEventListener("click", () => restartService("atvvoice.service"));
    document.getElementById("restartMapperBtn").addEventListener("click", () => restartService("g9n9n-remote.service"));
    document.getElementById("refreshLogsBtn").addEventListener("click", loadLogs);

    loadStatus();
    loadConfig();
  </script>
</body>
</html>
"""


def _json_response(status: int, payload: Any) -> tuple[int, str, bytes]:
    return status, "application/json", json.dumps(payload).encode("utf-8")


def _parse_json_body(raw_body: bytes | str | None, *, allow_empty: bool = False) -> dict[str, Any]:
    if raw_body is None:
        text = ""
    elif isinstance(raw_body, bytes):
        text = raw_body.decode("utf-8")
    else:
        text = raw_body

    if not text.strip():
        if allow_empty:
            return {}
        raise ValueError("Request body must not be empty")

    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object")
    return parsed


def _validate_post_headers(
    headers: Mapping[str, str] | None,
) -> tuple[int, str, bytes] | None:
    norm = {k.lower(): v for k, v in headers.items()} if headers else {}
    content_type = norm.get("content-type", "").strip().lower()
    if not content_type.startswith("application/json"):
        return _json_response(415, {"error": "Content-Type must be application/json"})
    if "origin" in norm:
        origin = norm["origin"].strip()
        if not _ALLOWED_ORIGIN_RE.match(origin):
            return _json_response(403, {"error": f"Forbidden Origin: {origin}"})
    return None


def handle_request(
    backend: ControlBackend,
    method: str,
    path: str,
    body: bytes | str | None = None,
    headers: Mapping[str, str] | None = None,
) -> tuple[int, str, bytes]:
    """Route an HTTP request to ControlBackend and return (status, content_type, body)."""
    parsed_url = urlsplit(path)
    route = parsed_url.path

    if route not in _KNOWN_PATHS:
        return _json_response(404, {"error": f"Not found: {route}"})

    if route == "/":
        if method != "GET":
            return _json_response(405, {"error": "Method not allowed"})
        return 200, "text/html; charset=utf-8", _HTML_PAGE.encode("utf-8")

    if route == "/api/status":
        if method != "GET":
            return _json_response(405, {"error": "Method not allowed"})
        return _json_response(200, backend.get_status())

    if route == "/api/config":
        if method == "GET":
            try:
                return _json_response(200, backend.get_config())
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                return _json_response(500, {"error": f"Invalid configuration: {exc}"})
        if method == "POST":
            header_err = _validate_post_headers(headers)
            if header_err is not None:
                return header_err
            try:
                payload = _parse_json_body(body)
                return _json_response(200, backend.update_config(payload))
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                return _json_response(400, {"error": str(exc)})
        return _json_response(405, {"error": "Method not allowed"})

    if route == "/api/mic/switch":
        if method != "POST":
            return _json_response(405, {"error": "Method not allowed"})
        header_err = _validate_post_headers(headers)
        if header_err is not None:
            return header_err
        try:
            payload = _parse_json_body(body, allow_empty=True)
            node_id = payload.get("node_id")
            return _json_response(200, backend.switch_mic(node_id=node_id))
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            return _json_response(400, {"error": str(exc)})
        except MicSwitcherError as exc:
            return _json_response(502, {"error": str(exc)})

    if route == "/api/service/restart":
        if method != "POST":
            return _json_response(405, {"error": "Method not allowed"})
        header_err = _validate_post_headers(headers)
        if header_err is not None:
            return header_err
        try:
            payload = _parse_json_body(body)
            service = payload.get("service")
            if not isinstance(service, str):
                raise ValueError("Missing or invalid 'service' field")
            return _json_response(200, backend.restart_service(service))
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            return _json_response(400, {"error": str(exc)})

    if route == "/api/logs":
        if method != "GET":
            return _json_response(405, {"error": "Method not allowed"})
        query = parse_qs(parsed_url.query)
        service_values = query.get("service")
        if not service_values or not service_values[0]:
            return _json_response(400, {"error": "Missing required query parameter: service"})
        service = service_values[0]
        lines = 50
        if "lines" in query and query["lines"]:
            try:
                lines = int(query["lines"][0])
            except ValueError:
                return _json_response(400, {"error": "Query parameter 'lines' must be an integer"})
        try:
            return _json_response(200, backend.get_logs(service, lines=lines))
        except (ValueError, TypeError) as exc:
            return _json_response(400, {"error": str(exc)})

    return _json_response(404, {"error": f"Not found: {route}"})


class _ControlCenterHandler(BaseHTTPRequestHandler):
    """HTTP request handler delegating to handle_request."""

    server: ControlCenterServer

    def _write_response(self, status: int, content_type: str, response_bytes: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(response_bytes)))
        self.end_headers()
        self.wfile.write(response_bytes)

    def _dispatch(self, method: str) -> None:
        raw_length = self.headers.get("Content-Length")
        length = 0
        if raw_length is not None and raw_length.strip() != "":
            try:
                length = int(raw_length)
            except ValueError:
                self._write_response(*_json_response(400, {"error": "Invalid Content-Length header"}))
                return
            if length < 0:
                self._write_response(*_json_response(400, {"error": "Content-Length must be non-negative"}))
                return
            if length > MAX_CONTENT_LENGTH:
                self._write_response(*_json_response(413, {"error": "Request body too large"}))
                return

        body = self.rfile.read(length) if length > 0 else None
        status, content_type, response_bytes = handle_request(
            self.server.backend, method, self.path, body, headers=self.headers
        )
        self._write_response(status, content_type, response_bytes)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def log_message(self, format: str, *args: object) -> None:
        """Suppress default stderr request logging."""


class ControlCenterServer(ThreadingHTTPServer):
    """Local-only HTTP server for the G9N9N Control Center Web UI."""

    def __init__(
        self,
        backend: ControlBackend,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
    ) -> None:
        self.backend = backend
        super().__init__((host, port), _ControlCenterHandler)

    @property
    def url(self) -> str:
        """Return the base HTTP URL for the bound server."""
        host, port = self.server_address[:2]
        return f"http://{host}:{port}"


def main() -> None:
    """Run the Control Center Web UI server on 127.0.0.1:8765."""
    backend = ControlBackend(runner=SubprocessCommandRunner())
    server = ControlCenterServer(backend=backend)
    print(f"G9N9N Control Center listening on {server.url}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
