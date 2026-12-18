# Spec v3: Quick Command Palette, Command Macros & Hex Vocabulary Sync

## Problem Statement

在日常使用 `Claude Code`、`Codex CLI`、`OpenCode`、`Antigravity` 等終端機 AI 工具進行 Vibe Coding 時，使用者常需要查看用量（如 `/usage`）、壓縮上下文（`/compact`）或呼叫特定 Skill，目前面臨三個痛點：
1. **工具前綴不統一**：`Claude Code` 與 `OpenCode` 自訂指令使用 `/`，`Codex CLI` 直接呼叫 Skill 使用 `$`，而 `OpenCode` Skill 偏重自然語言描述；無法用單一硬寫前綴通用。
2. **語音呼叫英文 Skill 易出錯**：透過語音輸入 kebab-case Skill 名稱常產生同音誤字或空格，導致精確斜線指令失敗。
3. **本機 Skill 數量龐大**：像 Matt Pocock 這類完整 Skill 套件包含數十個指令，若在只有上下左右與 OK 的遙控器上列出全部項目或做深層分類樹，操作會比直接打字更慢。

## Solution

在現有的 `Control Center` 與 `Key Mapper Daemon` 上擴充 v3 指令與詞彙系統：
- **Skill Discovery**：自動掃描本機 AI CLI 設定目錄與內建常用指令，依來源工具標記預設前綴（`/`、`$` 或無前綴）。
- **Command Macro**：支援將高頻指令（如 `/usage`）直接綁定在遙控器按鍵，透過 `wl-copy` + `Ctrl+Shift+V`（依設定決定是否自動補 `Enter`）精準貼進任何終端機。
- **Quick Command Palette**：遙控器端極簡浮動選單，只保留 `Pinned`（釘選常用）、`Recent`（最近使用）、`All`（全部＋語音模糊篩選）三個扁平分頁，左／右切分頁、上／下選項目、`OK` 送出。
- **Hex Vocabulary Sync**：透過 `hex vocabulary` CLI 將釘選／自訂指令與 `"sounds like"` 同音別名同步至 `Hex` 詞彙庫，從語音引擎層提升辨識準確率。

## User Stories

1. As a Vibe Coding developer, I want **Skill Discovery** to scan my local `Claude Code`, `Codex CLI`, `OpenCode`, and `Antigravity` skill/command directories, so that I do not have to manually type every installed command into a config file.
2. As a multi-tool user, I want each discovered command to carry its tool source and default prefix (`/` for Claude/OpenCode/built-in, `$` for Codex skills, or none for natural language), so that executing it inserts the syntax expected by that tool.
3. As a user, I want to manage **Command Macros** in the **Control Center** Web UI (label, command text, prefix, `auto_enter`, pinned status, and voice aliases), so that I can tailor what appears on my remote.
4. As a user, I want to bind a **Command Macro** directly to a **G9N9N** button in `AppConfig`, so that pressing one button immediately runs `/usage` or `/compact` in my focused terminal.
5. As a Wayland terminal user, I want **Command Macros** to deliver text via `wl-copy` + `Ctrl+Shift+V` (and optional `Enter`), so that special characters, slashes, and IME states never corrupt the command.
6. As a remote user with dozens of installed skills, I want a **Quick Command Palette** triggered from a single remote button, with only three flat tabs (`Pinned`, `Recent`, `All`), so that I never have to navigate deep nested folders.
7. As a remote user, I want `Pinned` to be the default tab showing only my 5–8 favorite commands, so that 90% of my operations take 1–2 button presses.
8. As a remote user, I want `Recent` to track my most recently executed commands in MRU order, so that repeated workflows stay at the top.
9. As a remote user, I want left/right D-pad presses inside the palette to switch between `Pinned`, `Recent`, and `All`, and up/down + `OK` to pick and execute a command.
10. As a remote user, I want pressing `Back` inside the palette to close it without sending anything to the terminal.
11. As a user searching a large `All` list, I want fuzzy matching against command names and aliases (including voice-dictated filter text), so that even imprecise speech narrows the list to the top matches.
12. As a **Hex** user, I want **Hex Vocabulary Sync** to push my pinned/custom command terms and `"sounds like"` spellings to `Hex` via `hex vocabulary add`, so that voice dictation recognizes kebab-case skill names accurately.
13. As a user, I want a one-click "Sync to Hex Vocabulary" action and status view in the **Control Center** Web UI, so that I can keep `Hex` aligned with my pinned skills.

## Implementation Decisions

- **Skill Discovery 模組**：新增純探索與模糊比對模組，讀取使用者主目錄與目前工作區常見 AI CLI 目錄的 `SKILL.md` / Markdown 指令檔（解析名稱、描述與來源工具），並合併內建高頻指令（如 `/usage`、`/compact`、`/clear`）。提供純字元模糊評分函式供 `All` 篩選與語音匹配使用。
- **AppConfig 擴充**：在 `AppConfig` 中新增 `macros` 清單（每筆含 `id`、`label`、`command`、`prefix`、`auto_enter`、`pinned`、`aliases`）、`recent_macro_ids`（MRU 記錄）以及 `palette_button` / 動作映射（新增 `"open_palette"` 與 `"macro:<id>"` 動作支援）。
- **Command Macro 送出模組**：透過既有 `CommandRunner` 接縫呼叫 `wl-copy` 將組裝後的字串（`prefix + command`）寫入剪貼簿，再透過 `VirtualKeyboardSink` 送出 `Ctrl+Shift+V`（終端機貼上）與可選的 `Enter`。
- **Quick Command Palette UI 與控制狀態**：
  - 擴充 `KeyMapper` 支援 `"open_palette"` 動作與選單開啟狀態（開啟時攔截上/下/左/右/OK/Back 導覽選單，關閉後恢復正常終端機映射）。
  - 選單介面整合進 `Control Center`（支援本機浮動/WebSocket 或輪詢視窗顯示 `Pinned` / `Recent` / `All` 分頁與即時高亮選中項），並與 `ControlBackend` 共享狀態。
- **Hex Vocabulary Sync**：透過 `CommandRunner` 封裝 `hex vocabulary list --json`（或純文字解析）與 `hex vocabulary add <term> <spellings...>`，在 Web UI 提供一鍵同步與結果回報。

## Testing Decisions

- **測試哲學**：只測試外部可觀察行為與狀態轉換，透過既有高層接縫注入假資料與假指令執行器，不依賴真實終端機視窗、Wayland 剪貼簿或實體遙控器。
- **延用與精簡測試接縫**：
  1. **既有 `CommandRunner` Seam**：用於測試 `wl-copy` 指令送出與 `hex vocabulary list/add` 同步。
  2. **既有 `KeyMapper` + `VirtualKeyboardSink` Seam**：用於測試直接綁定巨集按鍵、`open_palette` 模式切換下方向鍵/OK/Back 的狀態轉換，以及 `Ctrl+Shift+V` + `Enter` 輸出序列。
  3. **既有 `Web UI` HTTP API Seam + 暫存目錄 Seam**：用於測試 `Skill Discovery`（對暫存假目錄掃描 `SKILL.md` 與 `.md`）、模糊比對排序、`AppConfig` 巨集 CRUD 與 `/api/palette/*`、`/api/hex/vocabulary/sync` 端點。
- **涵蓋模組**：`Skill Discovery` 與模糊比對、`AppConfig` 巨集與 MRU 狀態、`Command Macro` 貼上送出、`Quick Command Palette` 導覽狀態機、`Hex Vocabulary Sync` 與 Web API 端點。

## Out of Scope

- 不針對個別終端機（如 GNOME Terminal / Kitty / WezTerm）實作專屬 IPC 插件（統一使用 Wayland 剪貼簿貼上）。
- 不實作遠端雲端帳號即時用量爬蟲（用量查詢以送出 `/usage` 指令為主）。
- 不在遙控器端實作多層巢狀資料夾分類樹。

## Further Notes

- 本規格延續 `GLOSSARY.md` 與 `ADR-0001`～`ADR-0006`，屬於 v3 擴充功能。
