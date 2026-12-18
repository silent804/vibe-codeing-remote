# Spec v2: Control Center (Tray + Web UI), Mic Switcher, Continuous Dictation & Distribution

## Problem Statement

完成第一階段基礎橋接後，實際日常使用與對外釋出仍面臨四個痛點：
1. **無法快速切換麥克風**：`G9N9N` 適合一段段下 Prompt，但長篇口述或開會時需要快速切回筆電內建麥克風，目前必須手動執行 `wpctl set-default`。
2. **設定與除錯門檻高**：`Gain`（0 vs 6 vs 20 dB）、`Frame Timeout`、`Keep-Alive`、遙控器 MAC 與按鍵映射目前寫死在程式碼或服務檔中，使用者無法透過圖形介面調整，也看不到 `atvvoice`、`g9n9n-remote`、`Hex` 與 `/dev/uinput` 的健康狀態。
3. **單次 60 秒串流限制與僅支援按住說話**：`G9N9N` 韌體約 60 秒會自動結束單次串流，且目前僅支援 `Hold-to-Talk`，缺乏 `Toggle` 模式與自動分段續錄（`Auto-Reopen`）。
4. **不具備完整發行包裝**：目前安裝需要手動安裝 `python3-venv`、`gcc`、`python3-dev` 現場編譯 `evdev`，尚未提供 `.deb` 套件、`.desktop` 啟動器與自動化發布流程。

## Solution

將專案演進為可完整發行的 Linux 桌面應用程式：
- **雙層 Control Center**：提供常駐 GNOME 系統列的 **Tray 圖示**（一鍵切換麥克風、狀態檢視、開啟設定）與 **本機 Web UI**（完整設定表單、按鍵映射編輯、即時診斷與日誌面板）。
- **Mic Switcher**：透過 `wpctl` 動態探索 PipeWire 音訊輸入源，支援在 UI 點選或按下遙控器 `Input` 鍵（`KEY_TV`）於 `Chromecast Remote` 與電腦麥克風間快速切換，並送出桌面通知。
- **彈性語音模式與 Auto-Reopen**：支援 `Hold-to-Talk` 與 `Toggle` 兩種模式、可自訂單次最長錄音秒數，並在啟用 `Auto-Reopen` 時於韌體 60 秒上限結束後自動轉寫上屏並透過 D-Bus `MicOpen` 續錄。
- **統一 AppConfig 與發行封裝**：集中管理設定於 `config.json`（免 `sudo` 同步套用至 `atvvoice` 與 `Key Mapper Daemon`），並提供 `.deb` 打包腳本、跨發行版安裝／移除腳本與 GitHub Actions 自動發布流程。

## User Stories

1. As a Linux desktop user, I want a GNOME system tray icon, so that I can see whether `G9N9N` and `ATVVoice` are connected and switch microphones with one click.
2. As a developer, I want to press the `G9N9N` Input button (`KEY_TV`) to toggle between the `Chromecast Remote` mic and my laptop's built-in mic, so that I can switch input sources without leaving my editor.
3. As a developer, I want a desktop notification (`notify-send`) whenever the active microphone changes, so that I always know which mic `Hex` will record from.
4. As a user, I want a local Web UI accessible from the tray menu or desktop launcher, so that I can configure all settings without editing JSON or systemd files.
5. As a user, I want to adjust `ATVVoice` `Gain (dB)`, `Keep-Alive (s)`, `Frame Timeout (s)`, and remote Bluetooth MAC in the Web UI, so that I can tune audio quality without clipping or premature timeouts.
6. As a user, I want to customize `G9N9N` button mappings, `Back` long-press threshold, and `Hex` trigger mode (`Hex CLI` vs hotkey) in the Web UI, so that the remote matches my personal workflow.
7. As a user, I want saving settings in the Web UI to persist `AppConfig` and automatically apply changes to `atvvoice.service` and `g9n9n-remote.service` without `sudo`, so that changes take effect immediately.
8. As a user, I want to choose between `Hold-to-Talk` and `Toggle` voice modes in the Web UI, so that I can either hold the button for short prompts or tap once for hands-free dictation.
9. As a user, I want an optional `Auto-Reopen` continuous dictation toggle, so that when `G9N9N` hits its ~60-second firmware stream limit, `Hex` transcribes the current segment and `ATVVoice` automatically reopens the mic for the next segment.
10. As a user, I want a configurable max recording duration per segment, so that I can prevent accidental infinite recording in `Toggle` mode.
11. As a user, I want a Diagnostics panel in the Web UI showing `atvvoice.service`, `g9n9n-remote.service`, `Hex`, Bluetooth connection, and `/dev/uinput` permission status along with recent logs, so that I can troubleshoot issues in seconds.
12. As a new user, I want `G9N9N` MAC address and PipeWire audio sources to be discovered dynamically instead of hardcoded, so that the application works out-of-the-box on any Linux machine.
13. As an Ubuntu/Debian user, I want to install the app via a `.deb` package that declares all system dependencies (`python3-evdev`, `python3-gi`, `gir1.2-ayatanaappindicator3-0.1`, `libnotify-bin`, `pipewire-bin`), so that I never need `gcc` or manual `venv` compilation.
14. As a user, I want an uninstall script and a first-run `ATVVoice` setup helper, so that I can cleanly install, update, or remove the entire stack.
15. As a maintainer, I want a GitHub Actions release workflow triggered on version tags, so that unit tests run automatically and `.deb` packages are published to GitHub Releases.

## Implementation Decisions

- **統一設定模型 (`AppConfig`)**：建立純資料模型與載入／儲存模組，負責讀寫 `~/.config/g9n9n-remote/config.json`（提供完整預設值與型別驗證），並能產生 `~/.config/atvvoice/env` 供 `atvvoice.service` 讀取 `G9N9N_MAC`、`G9N9N_GAIN`、`G9N9N_FRAME_TIMEOUT`、`G9N9N_KEEP_ALIVE`。
- **動態 PipeWire Mic Switcher**：透過解析 `wpctl status` 輸出，動態列舉系統所有 `Audio/Source` 節點與目前預設來源；不寫死節點 ID。切換時優先尋找 `Chromecast Remote`（`atvvoice`）與非藍牙遙控器的主要電腦麥克風進行對切，並呼叫 `notify-send` 通知使用者。
- **語音模式與 Auto-Reopen 狀態機**：
  - 擴充 `KeyMapper` 與語音狀態控制器以支援 `Hold-to-Talk` 與 `Toggle` 兩種模式，以及可選的最大錄音時間限制。
  - 在 `Auto-Reopen` 啟用且處於持續收音狀態時，若收到 `atvvoice` 因達到串流上限送出的結束訊號，先觸發 `Hex` 完成當前段落轉寫，再透過 D-Bus 呼叫 `org.atvvoice.Daemon.MicOpen` 開啟下一段串流。
- **Control Center Web UI**：使用 Python 標準庫 `http.server` 提供純本機（`127.0.0.1`）REST API 與內嵌單頁前端（HTML/CSS/JS），零外部前端建置工具依賴；提供設定讀寫、麥克風切換、服務重啟與診斷日誌查詢。
- **GNOME Tray 應用**：使用 `PyGObject`（`AyatanaAppIndicator3` + `Gtk`）實作輕量系統列圖示，定時輪詢狀態並提供「切換麥克風」、「開啟 Control Center Web UI」、「結束」選單；若系統缺少 GTK/AppIndicator 套件，Web UI 仍可獨立啟動運作。
- **發行與打包（ADR-0005）**：新增 `.deb` 建置腳本（將 udev 規則安裝於 `/lib/udev/rules.d/60-g9n9n-remote.rules`、systemd user units 於 `/usr/lib/systemd/user/`、桌面捷徑於 `/usr/share/applications/`）、移除腳本與 GitHub Actions tag release workflow。

## Testing Decisions

- **測試哲學**：沿用純外部行為測試原則，透過依賴注入接縫驗證狀態轉換、設定持久化、HTTP API 回應與指令封裝，不依賴真實 PipeWire、systemd、GTK 或藍牙硬體。
- **核心測試接縫（Testing Seams）**：
  1. **System Backend Seam (`CommandRunner`)**：將所有外部系統指令（`wpctl`、`systemctl --user`、`notify-send`、`busctl`、`journalctl`）抽象為可注入的執行介面，讓 **Mic Switcher**、**Diagnostics**、**Auto-Reopen** 與 **Config Apply** 都能以假輸出／假執行記錄進行完整 `unittest`。
  2. **既有 `KeyMapper` + `Clock` Seam**：擴充測試 `Toggle` 模式、最大錄音時間上限、`KEY_TV` 觸發麥克風切換回呼與動態 `AppConfig` 映射。
  3. **Web UI HTTP API Seam**：直接對 HTTP Request Handler／Router 注入暫存目錄的 `AppConfig` 與假 `SystemBackend`，驗證所有 API 端點的狀態碼與 JSON 回應。
- **涵蓋模組**：`AppConfig` 讀寫與 env 產生、PipeWire 來源解析與切換邏輯、`Toggle` 與 `Auto-Reopen` 狀態機、Web API 端點、以及打包／`.deb` 結構驗證測試。
- **測試基準**：延續專案既有 `tests/` 下的 `python3 -m unittest discover -s tests` 測試架構。

## Out of Scope

- 不自行實作 PipeWire 原生 C/FFI 綁定（維持呼叫標準 `wpctl` CLI）。
- 不實作遠端存取或跨網路認證（Web UI 僅綁定 `127.0.0.1` 本機迴路）。
- 不支援非 Linux 系統或非 GNOME/Wayland 專屬桌面環境客製化（Tray 依標準 AppIndicator 協定運作）。

## Further Notes

- 第一階段的 `GLOSSARY.md`、`docs/spec.md` 與 `docs/adr/0001..0002` 保持有效，本規格為第二階段演進規格。
