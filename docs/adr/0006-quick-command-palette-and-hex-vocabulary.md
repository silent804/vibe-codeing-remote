# ADR-0006: Quick Command Palette、單鍵 Macro 與 Hex Vocabulary 同步架構

- **狀態**：Accepted
- **日期**：2026-12-19

## 背景
使用 `Claude Code`、`Codex CLI`、`OpenCode` 等 AI CLI 時，呼叫 Skill 與查看狀態（如 `/usage`）的前綴詞各異（`/`、`$` 或自然語言），且語音辨識對英文 kebab-case Skill 名稱容易出現同音誤字；同時本機安裝的 Skill 數量眾多，遙控器選單若做深層分類將難以單手操作。

## 決策
1. **扁平 3 分頁 Quick Command Palette**：
   - 遙控器端只提供 `Pinned`（預設 5–8 個釘選高頻指令）、`Recent`（最近使用）與 `All`（全部＋語音模糊篩選），以左／右鍵切換分頁、上／下鍵選擇、`OK` 送出，避免深層目錄樹。
   - 同時支援將高頻 **Command Macro**（如 `/usage`）直接綁定在遙控器實體按鍵上。
2. **多工具前綴與貼上送出**：
   - **Skill Discovery** 自動掃描本機 Skills／Commands 並標記來源工具（僅用於決定預設前綴 `/`、`$` 或無前綴，以及在 Web UI 篩選釘選，不在遙控器端建立多層子目錄）。
   - 送出時採用 `wl-copy` + `Ctrl+Shift+V`（並依設定決定是否自動補 `Enter`），避免輸入法與鍵盤語系干擾。
3. **語音引擎端協同（Hex Vocabulary Sync）**：
   - 透過 `hex vocabulary list/add/remove` CLI，讓使用者在 Web UI 一鍵將釘選／自訂指令與其 `"sounds like"` 同音別名同步至 `Hex` 詞彙庫，從 STT 引擎層提升直接語音呼叫的準確率。
