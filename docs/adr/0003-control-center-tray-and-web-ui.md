# ADR-0003: 採用 GNOME Tray + 本機 Web UI 作為可發行控制中心

- **狀態**：Accepted
- **日期**：2026-12-19

## 背景
為將本專案從個人腳本演進為可完整釋出的 Linux 桌面程式，使用者需要能不透過編輯程式碼與 systemd 檔案，即可切換麥克風、調整 `Gain` / `Keep-Alive` / `Frame Timeout`、自訂按鍵映射並查看服務與權限診斷狀態。

## 決策
1. **雙層介面（Tray + Web UI）**：
   - **GNOME Tray 小圖示**（`PyGObject` / `AyatanaAppIndicator3`）：常駐系統列，提供「一鍵切換麥克風」、「目前狀態顯示」與「開啟設定中心」入口。
   - **本機 Web UI**（Python 內建 `http.server` + 單頁前端，監聽 `127.0.0.1`）：負責完整設定表單、按鍵映射編輯、服務健康檢查與即時日誌檢視；即使系統缺少 Tray 依賴仍可獨立使用。
2. **統一設定與免 `sudo` 套用**：
   - 所有設定持久化於 `~/.config/g9n9n-remote/config.json`。
   - Web UI 儲存設定時，自動同步寫入 `~/.config/atvvoice/env` 並透過 `systemctl --user restart` 套用至 `atvvoice.service` 與 `g9n9n-remote.service`。
3. **發行封裝**：提供 `.desktop` 應用程式啟動器、自動偵測裝置 MAC 與 PipeWire 節點（不寫死本機 ID）。
