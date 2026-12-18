# ADR-0004: 動態麥克風切換與突破 60 秒上限的持續語音架構

- **狀態**：Accepted
- **日期**：2026-12-19

## 背景
G9N9N 韌體單次 BLE 語音串流有約 60 秒上限，且使用者在長時間口述或會議情境下需要在「遙控器麥克風」與「電腦內建麥克風」之間快速切換，同時希望在遙控器上支援按住說話與免按住開關兩種模式。

## 決策
1. **動態麥克風切換（Mic Switcher）**：
   - 透過解析 `wpctl status` 動態探索 PipeWire 音訊輸入源，在 `Chromecast Remote`（`atvvoice`）與主要電腦麥克風之間切換，並發送桌面通知（`notify-send`）。
   - 遙控器 `Input` 鍵（`KEY_TV`）預設綁定為麥克風快速切換鍵。
2. **雙語音模式與自動續錄**：
   - 支援 `Hold-to-Talk`（按住說話）與 `Toggle`（點一下開／點一下關）兩種模式，以及可設定的單次最長錄音秒數上限。
   - 啟用 **Auto-Reopen** 時，當單次串流因遙控器 60 秒上限送出 `AUDIO_STOP` 而非使用者主動結束時，先通知 `Hex` 轉寫上屏，並透過 `atvvoice` D-Bus `org.atvvoice.Daemon.MicOpen` 自動開啟下一段收音。
