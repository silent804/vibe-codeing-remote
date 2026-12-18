# Glossary

本文件定義 `vibe-codeing-remote` 專案的共用術語與系統邊界。

- **G9N9N**：Google Chromecast with Google TV 隨附的藍牙語音遙控器（USB/BLE `18d1:9450`，硬體版本 `0x0110`）。透過標準藍牙 HID 傳送按鍵事件，並透過 Google 專有的 ATVV 協定傳送語音。
- **ATVV (Android TV Voice over BLE)**：Google 用於藍牙低功耗遙控器的專有語音串流 GATT 協定，使用 IMA-ADPCM 壓縮音訊，非標準 HFP/HSP 藍牙麥克風。
- **ATVVoice**：社群開源的 Linux Rust 背景服務（`b0o/ATVVoice`），負責透過 BlueZ/D-Bus 處理 ATVV 握手與解碼，並將 G9N9N 麥克風暴露為標準 PipeWire 虛擬輸入源。
- **Hex**：本機離線語音聽寫工具（`~/.local/bin/hex`），透過全域熱鍵（本專案設定為 `Ctrl+Alt+Space`）觸發錄音，從系統預設麥克風收音後轉為文字並貼上至目前聚焦視窗。
- **Key Mapper Daemon**：本專案實作的 Python 常駐程式。透過 `evdev` 獨佔攔截（`grab`）G9N9N 的 HID 輸入節點，並透過 `UInput` 虛擬鍵盤送出對應的通用控制鍵、AI CLI 快捷鍵與 Hex 觸發熱鍵。
- **Vibe Coding 控制模式**：針對終端機 AI 工具（如 `claude`、`opencode`、`agy`）與通用桌面操作最佳化的按鍵映射方案（包含方向導覽、送出、取消、中斷、模式切換與語音上屏）。
