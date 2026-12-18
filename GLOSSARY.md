# Glossary

本文件定義 `vibe-codeing-remote` 專案的共用術語與系統邊界。

- **G9N9N**：Google Chromecast with Google TV 隨附的藍牙語音遙控器（USB/BLE `18d1:9450`，硬體版本 `0x0110`）。透過標準藍牙 HID 傳送按鍵事件，並透過 Google 專有的 ATVV 協定傳送語音。
- **ATVV (Android TV Voice over BLE)**：Google 用於藍牙低功耗遙控器的專有語音串流 GATT 協定，使用 IMA-ADPCM 壓縮音訊，非標準 HFP/HSP 藍牙麥克風。
- **ATVVoice**：社群開源的 Linux Rust 背景服務（`b0o/ATVVoice`），負責透過 BlueZ/D-Bus 處理 ATVV 握手與解碼，並將 G9N9N 麥克風暴露為標準 PipeWire 虛擬輸入源。
- **Hex**：本機離線語音聽寫工具（`~/.local/bin/hex`），透過全域熱鍵（本專案設定為 `Ctrl+Alt+Space`）觸發錄音，從系統預設麥克風收音後轉為文字並貼上至目前聚焦視窗。
- **Key Mapper Daemon**：本專案實作的 Python 常駐程式。透過 `evdev` 獨佔攔截（`grab`）G9N9N 的 HID 輸入節點，並透過 `UInput` 虛擬鍵盤送出對應的通用控制鍵、AI CLI 快捷鍵與 Hex 觸發熱鍵。
- **Vibe Coding 控制模式**：針對終端機 AI 工具（如 `claude`、`opencode`、`agy`）與通用桌面操作最佳化的按鍵映射方案（包含方向導覽、送出、取消、中斷、模式切換與語音上屏）。
- **AppConfig (`config.json`)**：統一存放在 `~/.config/g9n9n-remote/config.json` 的使用者設定檔，涵蓋遙控器 MAC、ATVVoice 音訊參數（Gain / Keep-Alive / Frame Timeout）、語音模式、按鍵映射與長按門檻。
- **Mic Switcher**：透過 PipeWire (`wpctl`) 動態探索系統音訊輸入源，在 `Chromecast Remote` 與筆電／桌面預設麥克風之間快速切換（可由 UI 點擊或遙控器 `Input` 鍵 `KEY_TV` 觸發，並透過桌面通知提示）。
- **Control Center (Tray + Web UI)**：面向完整發行版的圖形控制中心。由 GNOME 系統列 Tray 圖示（提供快速切麥克風與狀態檢視）與本機 Web UI（提供完整設定、按鍵映射編輯、即時診斷與服務管理）組成。
- **語音模式（Hold-to-Talk / Toggle）**：`Hold-to-Talk` 為按住語音鍵說話、放開上屏；`Toggle` 為按一下開始持續收音、再按一下結束。搭配 **Auto-Reopen（自動分段續錄）** 可在到達韌體約 60 秒串流上限時自動分段上屏並透過 D-Bus `MicOpen` 續錄。
- **Command Macro**：綁定在遙控器單鍵或 Quick Command Palette 內的 AI CLI 指令動作（包含來源前綴 `/`、`$` 或無前綴、指令字串，以及是否自動送出 `Enter`），透過剪貼簿貼上＋虛擬鍵盤送出。
- **Quick Command Palette**：遙控器端極簡快速指令選單，僅保留 `Pinned（釘選常用）`、`Recent（最近使用）`、`All（全部）` 三個扁平分頁，支援方向鍵導覽與語音模糊篩選。
- **Skill Discovery**：自動掃描本機 AI CLI 設定目錄（如 `~/.claude/`、`~/.codex/`、`~/.config/opencode/`、`~/.gemini/config/skills/`）與內建指令，作為 Web UI 管理釘選清單與模糊比對的資料來源。
- **Hex Vocabulary Sync**：透過 `hex vocabulary add/remove/list` CLI 將常用的 Skill 名稱、Slash Command 與同音別名（"sounds like" spellings）同步寫入 `Hex` 詞彙庫，從語音辨識引擎端直接提升準確率。
