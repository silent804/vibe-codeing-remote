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
        "/api/skills",
        "/api/skills/refresh",
        "/api/macros",
        "/api/palette",
        "/api/palette/action",
        "/api/hex/vocabulary/sync",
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
    button.danger {
      background: #7f1d1d;
      color: #fecaca;
    }
    button.danger:hover { background: #991b1b; }
    .split-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
      gap: 1rem;
    }
    .macro-row, .skill-row {
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 0.65rem 0.75rem;
      background: #0f172a;
      margin-bottom: 0.6rem;
    }
    .macro-row-head, .skill-row-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      flex-wrap: wrap;
      margin-bottom: 0.45rem;
    }
    .macro-fields {
      display: grid;
      grid-template-columns: 90px 1fr 1fr;
      gap: 0.45rem;
      align-items: center;
    }
    .macro-fields input, .macro-fields select {
      margin-bottom: 0;
    }
    .pill {
      display: inline-block;
      padding: 0.15rem 0.5rem;
      border-radius: 999px;
      font-size: 0.75rem;
      border: 1px solid var(--border);
      color: var(--muted);
    }
    .palette-overlay {
      position: fixed;
      top: 4.25rem;
      right: 1.25rem;
      width: min(440px, calc(100vw - 2rem));
      background: #111c33;
      border: 1px solid var(--accent);
      border-radius: 12px;
      padding: 0.9rem;
      box-shadow: 0 18px 40px rgba(0, 0, 0, 0.55);
      z-index: 40;
      display: none;
    }
    .palette-overlay.open { display: block; }
    .palette-tabs {
      display: flex;
      gap: 0.4rem;
      margin-bottom: 0.6rem;
    }
    .palette-tab {
      flex: 1;
      background: #1e293b;
      color: var(--muted);
      border: 1px solid var(--border);
    }
    .palette-tab.active {
      background: var(--accent);
      color: #082f49;
      border-color: var(--accent);
    }
    .palette-items {
      max-height: 260px;
      overflow-y: auto;
      margin: 0.5rem 0;
    }
    .palette-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      padding: 0.45rem 0.6rem;
      border-radius: 6px;
      border: 1px solid transparent;
      cursor: pointer;
    }
    .palette-item.selected {
      background: #1e293b;
      border-color: var(--accent);
    }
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
    <div class="toolbar" style="margin:0;">
      <div class="badges" id="statusBadges"></div>
      <button type="button" class="secondary" id="togglePaletteBtn">Command Palette</button>
    </div>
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
      <div class="row-check">
        <input id="notify_connection" type="checkbox" />
        <label for="notify_connection" style="margin:0;color:var(--text);">Desktop notifications on connect/disconnect</label>
      </div>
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
      <h2>
        Command Macros &amp; Skill Discovery
        <div class="toolbar" style="margin:0;">
          <label for="skill_prefix" style="margin:0;font-size:0.85rem;color:var(--muted);">Global Skill Prefix</label>
          <select id="skill_prefix" style="width:auto;margin:0;">
            <option value="auto">Auto (by source)</option>
            <option value="/">/ (Claude / Antigravity)</option>
            <option value="$">$ (Codex CLI)</option>
            <option value="">(none / natural)</option>
          </select>
          <button type="button" id="syncHexVocabBtn">Sync to Hex Vocabulary</button>
        </div>
      </h2>
      <div id="hexSyncStatus" style="font-size:0.85rem;color:var(--muted);margin-bottom:0.8rem;">
        Sync pinned and custom command terms + voice aliases to Hex vocabulary.
      </div>
      <div class="split-grid">
        <div>
          <h3 style="margin:0 0 0.6rem;font-size:0.95rem;">Pinned Palette (Left — Remote Pinned Tab)</h3>
          <div id="macrosList">Loading pinned macros...</div>
          <div class="macro-row">
            <div class="macro-row-head">
              <strong>Add Custom Macro</strong>
              <button type="button" id="addCustomMacroBtn">Add Macro</button>
            </div>
            <div class="macro-fields">
              <select id="newMacroPrefix">
                <option value="/">/</option>
                <option value="$">$</option>
                <option value="">(none)</option>
              </select>
              <input id="newMacroLabel" type="text" placeholder="Label (e.g. Usage)" />
              <input id="newMacroCommand" type="text" placeholder="Command (e.g. usage)" />
            </div>
            <div class="toolbar" style="margin:0.5rem 0 0;">
              <input id="newMacroAliases" type="text" placeholder="Voice aliases (comma-separated)" style="flex:1;margin:0;" />
              <label style="margin:0;display:flex;align-items:center;gap:0.3rem;color:var(--text);">
                <input id="newMacroAutoEnter" type="checkbox" checked /> Enter
              </label>
              <label style="margin:0;display:flex;align-items:center;gap:0.3rem;color:var(--text);">
                <input id="newMacroPinned" type="checkbox" checked /> Pinned
              </label>
            </div>
          </div>
        </div>
        <div>
          <h3 style="margin:0 0 0.6rem;font-size:0.95rem;">All Skills (Right — Click &larr; Pin to Add)</h3>
          <div class="toolbar">
            <select id="skillSourceFilter" style="width:auto;margin:0;">
              <option value="">All Sources</option>
              <option value="builtin">builtin</option>
              <option value="claude">claude</option>
              <option value="codex">codex</option>
              <option value="opencode">opencode</option>
              <option value="antigravity">antigravity</option>
            </select>
            <input id="skillSearchInput" type="text" placeholder="Filter skills (e.g. tdd, grill me, usage)..." style="flex:1;margin:0;" />
            <button type="button" class="secondary" id="searchSkillsBtn">Search</button>
            <button type="button" class="secondary" id="refreshSkillsBtn" title="Re-scan local AI CLI skill directories">↻ Refresh</button>
          </div>
          <div id="skillsList">Loading skills...</div>
        </div>
      </div>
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

  <aside class="palette-overlay" id="paletteOverlay" aria-label="Quick Command Palette">
    <div class="macro-row-head">
      <strong style="color:var(--accent);">Quick Command Palette</strong>
      <div class="toolbar" style="margin:0;">
        <button type="button" class="secondary" id="paletteUpBtn">Up</button>
        <button type="button" class="secondary" id="paletteDownBtn">Down</button>
        <button type="button" id="paletteConfirmBtn">Run</button>
        <button type="button" class="secondary" id="paletteCloseBtn">Close</button>
      </div>
    </div>
    <div class="palette-tabs">
      <button type="button" class="palette-tab" data-tab="pinned">Pinned</button>
      <button type="button" class="palette-tab" data-tab="recent">Recent</button>
      <button type="button" class="palette-tab" data-tab="all">All</button>
    </div>
    <input id="paletteQueryInput" type="text" placeholder="Fuzzy filter commands..." style="margin-bottom:0.35rem;" />
    <div class="palette-items" id="paletteItems"></div>
  </aside>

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
        document.getElementById("notify_connection").checked = cfg.notify_connection !== false;
        document.getElementById("skill_prefix").value = cfg.skill_prefix ?? "auto";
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
          notify_connection: document.getElementById("notify_connection").checked,
          max_recording_s: parseInt(document.getElementById("max_recording_s").value, 10),
          hex_mode: document.getElementById("hex_mode").value,
          hex_hotkey: document.getElementById("hex_hotkey").value.trim(),
          long_press_threshold_s: parseFloat(document.getElementById("long_press_threshold_s").value),
          skill_prefix: document.getElementById("skill_prefix").value,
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

    function parseAliases(raw) {
      return String(raw || "").split(",").map(s => s.trim()).filter(Boolean);
    }

    function buildPrefixSelect(currentPrefix) {
      const sel = document.createElement("select");
      for (const [val, label] of [["/", "/"], ["$", "$"], ["", "(none)"]]) {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = label;
        if (val === currentPrefix) opt.selected = true;
        sel.appendChild(opt);
      }
      return sel;
    }

    let currentMacros = [];
    let currentSkills = [];

    function renderMacros(macros) {
      currentMacros = macros || [];
      const container = document.getElementById("macrosList");
      const pinnedMacros = currentMacros.filter(m => Boolean(m.pinned));
      const unpinnedMacros = currentMacros.filter(m => !m.pinned);
      if (!pinnedMacros.length && !unpinnedMacros.length) {
        container.textContent = "No pinned macros. Click ← Pin on any skill on the right.";
        return;
      }
      const makeMacroRow = (macro) => {
        const row = document.createElement("div");
        row.className = "macro-row";

        const head = document.createElement("div");
        head.className = "macro-row-head";

        const titleWrap = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = macro.label + " ";
        const idPill = document.createElement("span");
        idPill.className = "pill";
        idPill.textContent = "macro:" + macro.id;
        titleWrap.appendChild(title);
        titleWrap.appendChild(idPill);

        const actions = document.createElement("div");
        actions.className = "toolbar";
        actions.style.margin = "0";

        const fields = document.createElement("div");
        fields.className = "macro-fields";
        const prefixSel = buildPrefixSelect(macro.prefix || "");
        const labelInput = document.createElement("input");
        labelInput.type = "text";
        labelInput.value = macro.label || "";
        const cmdInput = document.createElement("input");
        cmdInput.type = "text";
        cmdInput.value = macro.command || "";
        fields.appendChild(prefixSel);
        fields.appendChild(labelInput);
        fields.appendChild(cmdInput);

        const extra = document.createElement("div");
        extra.className = "toolbar";
        extra.style.margin = "0.5rem 0 0";
        const aliasesInput = document.createElement("input");
        aliasesInput.type = "text";
        aliasesInput.placeholder = "Voice aliases";
        aliasesInput.value = (macro.aliases || []).join(", ");
        aliasesInput.style.flex = "1";
        aliasesInput.style.margin = "0";

        const enterLabel = document.createElement("label");
        enterLabel.style.margin = "0";
        enterLabel.style.display = "flex";
        enterLabel.style.alignItems = "center";
        enterLabel.style.gap = "0.3rem";
        enterLabel.style.color = "var(--text)";
        const enterBox = document.createElement("input");
        enterBox.type = "checkbox";
        enterBox.checked = Boolean(macro.auto_enter);
        enterLabel.appendChild(enterBox);
        enterLabel.appendChild(document.createTextNode("Enter"));

        extra.appendChild(aliasesInput);
        extra.appendChild(enterLabel);

        const buildPayload = (pinnedVal) => ({
          id: macro.id,
          label: labelInput.value.trim(),
          command: cmdInput.value.trim(),
          prefix: prefixSel.value,
          auto_enter: enterBox.checked,
          pinned: pinnedVal,
          aliases: parseAliases(aliasesInput.value),
          source: macro.source || "custom",
        });

        const shuttleBtn = document.createElement("button");
        shuttleBtn.type = "button";
        shuttleBtn.className = "secondary";
        shuttleBtn.textContent = macro.pinned ? "Unpin →" : "← Pin";
        shuttleBtn.addEventListener("click", () => upsertMacro(buildPayload(!macro.pinned)));

        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "secondary";
        saveBtn.textContent = "Save";
        saveBtn.addEventListener("click", () => upsertMacro(buildPayload(Boolean(macro.pinned))));

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "danger";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", () => deleteMacro(macro.id));

        actions.appendChild(shuttleBtn);
        actions.appendChild(saveBtn);
        actions.appendChild(delBtn);
        head.appendChild(titleWrap);
        head.appendChild(actions);

        row.appendChild(head);
        row.appendChild(fields);
        row.appendChild(extra);
        return row;
      };

      const nodes = [];
      if (!pinnedMacros.length) {
        const emptyNote = document.createElement("div");
        emptyNote.style.color = "var(--muted)";
        emptyNote.style.fontSize = "0.85rem";
        emptyNote.style.marginBottom = "0.6rem";
        emptyNote.textContent = "No pinned items yet. Click ← Pin on the right to add.";
        nodes.push(emptyNote);
      } else {
        for (const m of pinnedMacros) {
          nodes.push(makeMacroRow(m));
        }
      }
      if (unpinnedMacros.length) {
        const subHead = document.createElement("div");
        subHead.style.color = "var(--muted)";
        subHead.style.fontSize = "0.82rem";
        subHead.style.margin = "0.75rem 0 0.35rem";
        subHead.textContent = "Unpinned Saved Macros";
        nodes.push(subHead);
        for (const m of unpinnedMacros) {
          nodes.push(makeMacroRow(m));
        }
      }
      container.replaceChildren(...nodes);
    }

    async function loadMacros() {
      try {
        const res = await api("/api/macros");
        renderMacros(res.macros || []);
      } catch (err) {
        notify("Macros error: " + err.message, true);
      }
    }

    async function upsertMacro(payload) {
      try {
        await api("/api/macros", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(payload),
        });
        notify("Saved macro: " + payload.id);
        await loadMacros();
        await loadSkills();
        await loadConfig();
        await loadPalette();
      } catch (err) {
        notify("Macro save failed: " + err.message, true);
      }
    }

    async function deleteMacro(id) {
      try {
        await api("/api/macros", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ action: "delete", id }),
        });
        notify("Deleted macro: " + id);
        await loadMacros();
        await loadSkills();
        await loadConfig();
        await loadPalette();
      } catch (err) {
        notify("Macro delete failed: " + err.message, true);
      }
    }

    function renderSkills(skills) {
      currentSkills = skills || [];
      const container = document.getElementById("skillsList");
      const sourceFilter = document.getElementById("skillSourceFilter").value || "";
      const pinnedIds = new Set(currentMacros.filter(m => m.pinned).map(m => m.id));
      const pinnedCmds = new Set(
        currentMacros.filter(m => m.pinned).map(m => `${m.source || ""}:${m.command || ""}`)
      );
      const available = currentSkills.filter(skill => {
        if (sourceFilter && skill.source !== sourceFilter) return false;
        if (pinnedIds.has(skill.id)) return false;
        if (skill.source === "builtin" && currentMacros.some(m => m.pinned && m.command === skill.command && m.source === "builtin")) {
          return false;
        }
        if (pinnedCmds.has(`${skill.source || ""}:${skill.command || ""}`)) return false;
        return true;
      });
      if (!available.length) {
        container.textContent = "No unpinned matching skills.";
        return;
      }
      const nodes = available.map(skill => {
        const row = document.createElement("div");
        row.className = "skill-row";

        const head = document.createElement("div");
        head.className = "skill-row-head";

        const info = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = (skill.prefix || "") + skill.command + " ";
        const srcPill = document.createElement("span");
        srcPill.className = "pill";
        srcPill.textContent = skill.source || "unknown";
        info.appendChild(title);
        info.appendChild(srcPill);

        const addBtn = document.createElement("button");
        addBtn.type = "button";
        addBtn.textContent = "← Pin";
        addBtn.addEventListener("click", () => upsertMacro({
          id: skill.id,
          label: skill.label || skill.command,
          command: skill.command,
          prefix: skill.prefix || "",
          auto_enter: Boolean(skill.auto_enter),
          pinned: true,
          aliases: skill.aliases || [],
          source: skill.source || "custom",
        }));

        head.appendChild(addBtn);
        head.appendChild(info);
        row.appendChild(head);

        if (skill.description) {
          const desc = document.createElement("div");
          desc.style.fontSize = "0.82rem";
          desc.style.color = "var(--muted)";
          desc.textContent = skill.description;
          row.appendChild(desc);
        }
        return row;
      });
      container.replaceChildren(...nodes);
    }

    async function loadSkills() {
      try {
        const q = document.getElementById("skillSearchInput").value || "";
        const res = await api(`/api/skills?q=${encodeURIComponent(q)}`);
        renderSkills(res.skills || []);
      } catch (err) {
        notify("Skills error: " + err.message, true);
      }
    }

    async function refreshSkills() {
      try {
        const q = document.getElementById("skillSearchInput").value || "";
        const res = await api("/api/skills/refresh", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ query: q }),
        });
        renderSkills(res.skills || []);
        await loadPalette();
        notify(`Refreshed ${res.total ?? (res.skills || []).length} skills.`);
      } catch (err) {
        notify("Skills refresh failed: " + err.message, true);
      }
    }

    async function syncHexVocabulary() {
      try {
        const res = await api("/api/hex/vocabulary/sync", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: "{}",
        });
        const statusEl = document.getElementById("hexSyncStatus");
        const summary = `Added: ${res.added.length}, Skipped: ${res.skipped.length}, Errors: ${res.errors.length}`;
        statusEl.textContent = res.errors.length ? `${summary} (${res.errors[0]})` : summary;
        notify("Hex vocabulary sync complete.");
      } catch (err) {
        notify("Hex sync failed: " + err.message, true);
      }
    }

    function renderPalette(snap) {
      const overlay = document.getElementById("paletteOverlay");
      overlay.classList.toggle("open", Boolean(snap.is_open));

      document.querySelectorAll(".palette-tab").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.tab === snap.active_tab);
      });

      const queryInput = document.getElementById("paletteQueryInput");
      if (document.activeElement !== queryInput && queryInput.value !== (snap.query || "")) {
        queryInput.value = snap.query || "";
      }

      const list = document.getElementById("paletteItems");
      const items = snap.items || [];
      if (!items.length) {
        list.textContent = "No commands in this tab.";
        return;
      }
      const nodes = items.map((item, idx) => {
        const row = document.createElement("div");
        row.className = "palette-item" + (idx === snap.selected_index ? " selected" : "");

        const left = document.createElement("span");
        left.textContent = (item.prefix || "") + item.command;

        const right = document.createElement("span");
        right.className = "pill";
        right.textContent = item.source || "macro";

        row.appendChild(left);
        row.appendChild(right);
        return row;
      });
      list.replaceChildren(...nodes);
    }

    async function loadPalette() {
      try {
        const snap = await api("/api/palette");
        renderPalette(snap);
      } catch (_) {
        // Ignore transient polling errors
      }
    }

    async function sendPaletteAction(payload) {
      try {
        const snap = await api("/api/palette/action", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(payload),
        });
        renderPalette(snap);
      } catch (err) {
        notify("Palette error: " + err.message, true);
      }
    }

    document.getElementById("toggleMicBtn").addEventListener("click", () => switchMic(null));
    document.getElementById("saveConfigBtn").addEventListener("click", saveConfig);
    document.getElementById("skill_prefix").addEventListener("change", async (ev) => {
      try {
        await api("/api/config", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ skill_prefix: ev.target.value }),
        });
        notify("Global skill prefix updated.");
        await loadPalette();
      } catch (err) {
        notify("Failed to update skill prefix: " + err.message, true);
      }
    });
    document.getElementById("restartAtvvoiceBtn").addEventListener("click", () => restartService("atvvoice.service"));
    document.getElementById("restartMapperBtn").addEventListener("click", () => restartService("g9n9n-remote.service"));
    document.getElementById("refreshLogsBtn").addEventListener("click", loadLogs);
    document.getElementById("syncHexVocabBtn").addEventListener("click", syncHexVocabulary);
    document.getElementById("searchSkillsBtn").addEventListener("click", loadSkills);
    document.getElementById("refreshSkillsBtn").addEventListener("click", refreshSkills);
    document.getElementById("skillSearchInput").addEventListener("input", loadSkills);
    document.getElementById("skillSourceFilter").addEventListener("change", () => renderSkills(currentSkills));
    document.getElementById("addCustomMacroBtn").addEventListener("click", () => {
      const label = document.getElementById("newMacroLabel").value.trim();
      const command = document.getElementById("newMacroCommand").value.trim();
      const prefix = document.getElementById("newMacroPrefix").value;
      const aliases = parseAliases(document.getElementById("newMacroAliases").value);
      const autoEnter = document.getElementById("newMacroAutoEnter").checked;
      const pinned = document.getElementById("newMacroPinned").checked;
      const slug = (command || label).toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-|-$/g, "") || "custom";
      upsertMacro({
        id: slug,
        label: label || command,
        command,
        prefix,
        auto_enter: autoEnter,
        pinned,
        aliases,
        source: "custom",
      });
    });

    document.getElementById("togglePaletteBtn").addEventListener("click", () => sendPaletteAction({ action: "toggle" }));
    document.getElementById("paletteCloseBtn").addEventListener("click", () => sendPaletteAction({ action: "close" }));
    document.getElementById("paletteUpBtn").addEventListener("click", () => sendPaletteAction({ action: "move_up" }));
    document.getElementById("paletteDownBtn").addEventListener("click", () => sendPaletteAction({ action: "move_down" }));
    document.getElementById("paletteConfirmBtn").addEventListener("click", () => sendPaletteAction({ action: "confirm" }));
    document.querySelectorAll(".palette-tab").forEach(btn => {
      btn.addEventListener("click", () => sendPaletteAction({ action: "set_tab", tab: btn.dataset.tab }));
    });
    document.getElementById("paletteQueryInput").addEventListener("input", e => {
      sendPaletteAction({ action: "set_query", query: e.target.value });
    });

    loadStatus();
    loadConfig();
    loadMacros();
    loadSkills();
    loadPalette();
    setInterval(loadPalette, 1500);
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

    if route == "/api/skills":
        if method != "GET":
            return _json_response(405, {"error": "Method not allowed"})
        query = parse_qs(parsed_url.query)
        q = query.get("q", [""])[0]
        try:
            return _json_response(200, backend.list_skills(query=q))
        except (ValueError, TypeError) as exc:
            return _json_response(400, {"error": str(exc)})

    if route == "/api/skills/refresh":
        if method != "POST":
            return _json_response(405, {"error": "Method not allowed"})
        header_err = _validate_post_headers(headers)
        if header_err is not None:
            return header_err
        try:
            payload = _parse_json_body(body) if body else {}
            q = payload.get("query", "")
            return _json_response(200, backend.refresh_skills(query=q))
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            return _json_response(400, {"error": str(exc)})

    if route == "/api/macros":
        if method == "GET":
            return _json_response(200, backend.get_macros())
        if method == "POST":
            header_err = _validate_post_headers(headers)
            if header_err is not None:
                return header_err
            try:
                payload = _parse_json_body(body)
                action = payload.get("action")
                if action == "delete" or payload.get("delete") is True:
                    macro_id = payload.get("id")
                    if not isinstance(macro_id, str):
                        raise ValueError("Missing or invalid 'id' field")
                    return _json_response(200, backend.delete_macro(macro_id))
                macro_payload = payload.get("macro") if isinstance(payload.get("macro"), dict) else payload
                if "action" in macro_payload and action in ("upsert", "toggle", "toggle_pin", "import"):
                    macro_payload = {k: v for k, v in macro_payload.items() if k != "action"}
                return _json_response(200, backend.upsert_macro(macro_payload))
            except (json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
                return _json_response(400, {"error": str(exc)})
        return _json_response(405, {"error": "Method not allowed"})

    if route == "/api/palette":
        if method != "GET":
            return _json_response(405, {"error": "Method not allowed"})
        return _json_response(200, backend.get_palette())

    if route == "/api/palette/action":
        if method != "POST":
            return _json_response(405, {"error": "Method not allowed"})
        header_err = _validate_post_headers(headers)
        if header_err is not None:
            return header_err
        try:
            payload = _parse_json_body(body)
            action = payload.get("action")
            tab = payload.get("tab")
            query_text = payload.get("query")
            if action is None and isinstance(tab, str):
                action = "set_tab"
            if not isinstance(action, str) or not action.strip():
                raise ValueError("Missing or invalid 'action' field")
            if query_text is not None and not isinstance(query_text, str):
                raise ValueError("'query' must be a string")
            if tab is not None and not isinstance(tab, str):
                raise ValueError("'tab' must be a string")
            return _json_response(
                200,
                backend.palette_action(action.strip(), query=query_text, tab=tab),
            )
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            return _json_response(400, {"error": str(exc)})

    if route == "/api/hex/vocabulary/sync":
        if method != "POST":
            return _json_response(405, {"error": "Method not allowed"})
        header_err = _validate_post_headers(headers)
        if header_err is not None:
            return header_err
        try:
            _parse_json_body(body, allow_empty=True)
            return _json_response(200, backend.sync_hex_vocabulary())
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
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
