# ADR-0002: 採用 evdev 獨佔攔截與 UInput 虛擬鍵盤進行按鍵映射與 Hex 聯動

- **狀態**：Accepted
- **日期**：2026-12-19

## 背景
系統環境為 `ubuntu:GNOME` + Wayland。G9N9N 連線後會被 Linux 識別為標準 HID 鍵盤（`/dev/input/event*`）。若不攔截原始事件，Back、Home、YouTube、Netflix 等按鍵會觸發系統預設行為或無效鍵碼；同時 GNOME Wayland 對 `wtype` 等虛擬鍵盤協定支援受限。

## 決策
1. 使用 Python `evdev` 對 G9N9N 輸入裝置執行獨佔攔截（`grab`），並透過 `/dev/uinput` 建立虛擬鍵盤送出映射後的按鍵與組合鍵。
2. 語音鍵（Assistant）映射為按住/送出 Hex 的全域觸發熱鍵 **`Ctrl+Alt+Space`**，由 `ATVVoice` 提供音訊串流、Hex 完成離線辨識與上屏。
3. 透過 `udev` 規則賦予執行使用者讀取 `/dev/input/event*` 與寫入 `/dev/uinput` 的權限，避免以 `root` 執行常駐程式。

## 影響
- **優點**：在 Wayland / GNOME 下穩定運作，支援所有單鍵與組合鍵（`Ctrl+C`、`Shift+Tab`、`Alt+Tab`、`Ctrl+Alt+Space`），且可完全自訂遙控器行為。
- **缺點**：需一次性套用 `udev` 規則；獨佔攔截期間，未在映射表內定義的按鍵預設不會透傳至系統。
