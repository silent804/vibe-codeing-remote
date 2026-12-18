# Spec: G9N9N Vibe Coding Remote Control & Voice Integration

## Problem Statement

在 Linux（`ubuntu:GNOME` + Wayland + PipeWire）環境下使用 Chromecast Voice Remote（**G9N9N**）進行 Vibe Coding 時，面臨兩個問題：
1. G9N9N 的麥克風使用 Google 專有的 **ATVV** BLE GATT 協定與 IMA-ADPCM 編碼，Linux 無法直接將其當作系統麥克風給本機離線聽寫工具 **Hex** 收音。
2. G9N9N 連線後雖被識別為標準藍牙 HID 鍵盤，但 Back、Home、YouTube、Netflix、語音鍵等原始鍵碼無法直接對應 **Hex** 觸發熱鍵（`Ctrl+Alt+Space`）與終端機 AI 工具（`claude`、`opencode`、`agy`）的常用操作。

## Solution

建立一套基於 **ATVVoice**（負責 BLE ATVV 音訊串流與 PipeWire 虛擬麥克風）與 **Key Mapper Daemon**（負責 `evdev` 獨佔攔截與 `UInput` 虛擬鍵盤映射）的整合方案：
- 語音鍵按下／放開時同步觸發 **Hex** 全域熱鍵 `Ctrl+Alt+Space`，搭配 **ATVVoice** 提供的 PipeWire 虛擬麥克風完成離線語音轉文字上屏。
- 遙控器其餘按鍵映射為通用桌面控制與 **Vibe Coding 控制模式** 快捷鍵，讓使用者能單手用遙控器完成語音輸入、導覽、送出、取消、中斷與切換視窗。
- 透過 `udev` 規則與 systemd user service，讓整套流程在非 `root` 權限下開機自動就緒、藍牙休眠喚醒後自動重連。

## User Stories

1. As a Vibe Coding developer on Linux, I want **ATVVoice** to expose my **G9N9N** microphone as a PipeWire virtual source, so that **Hex** can record my voice without custom BLE decoding code in the key mapper.
2. As a **Hex** user, I want pressing and holding the **G9N9N** Voice (Assistant) button to hold `Ctrl+Alt+Space` and releasing it to release `Ctrl+Alt+Space`, so that my speech is transcribed and pasted into the focused terminal or editor.
3. As a terminal AI user (`claude`, `opencode`, `agy`), I want the **G9N9N** D-pad (Up/Down/Left/Right) to emit standard arrow keys, so that I can browse prompt history and navigate interactive permission menus.
4. As a terminal AI user, I want the **G9N9N** OK (Select) button to emit `Enter`, so that I can submit prompts and confirm menu selections with one click.
5. As a terminal AI user, I want the **G9N9N** Back button to emit `Esc` on short press, so that I can dismiss dialogs or exit interactive modes.
6. As a terminal AI user, I want the **G9N9N** Back button long press (or Mute button) to emit `Ctrl+C`, so that I can immediately interrupt a runaway AI generation or command.
7. As a terminal AI user, I want the **G9N9N** Home button to emit `Shift+Tab`, so that I can toggle planning/auto-accept modes in supported AI CLIs.
8. As a desktop developer, I want the **G9N9N** YouTube button to emit `Alt+Tab`, so that I can switch between my terminal and browser/editor without touching the keyboard.
9. As a voice dictation user, I want the **G9N9N** Netflix button to emit `Ctrl+U`, so that I can quickly clear the current terminal input line if speech recognition misheard me.
10. As a terminal AI user, I want the **G9N9N** Vol+ / Vol- buttons to emit `PageUp` / `PageDown`, so that I can scroll through long AI responses in the terminal.
11. As a Linux desktop user, I want the **Key Mapper Daemon** to exclusively grab the **G9N9N** HID input device, so that raw TV remote keycodes do not trigger unintended GNOME/system actions.
12. As a Linux desktop user, I want the **Key Mapper Daemon** to automatically detect when **G9N9N** disconnects (Bluetooth sleep) and re-attach when it wakes up, so that I never have to manually restart the daemon.
13. As a Linux user, I want a `udev` rule and setup script, so that the **Key Mapper Daemon** can read `/dev/input/event*` and write `/dev/uinput` without running as `root`.
14. As a Linux user, I want a systemd user service template and setup guide for **ATVVoice** and **Key Mapper Daemon**, so that both run automatically in the background after login.

## Implementation Decisions

- **語音串流邊界（ADR-0001）**：不自行實作 ATVV / ADPCM 解碼，系統依賴 `b0o/ATVVoice` 作為獨立背景服務提供 PipeWire 虛擬麥克風；本專案提供安裝與 systemd 設定指引／腳本。
- **按鍵映射架構（ADR-0002）**：以 Python 實作 **Key Mapper Daemon**，核心分為三個模組邊界：
  1. **Device Discovery & Watcher**：依 Vendor/Product ID（`18d1:9450`）或裝置名稱（`Chromecast Remote`）自動尋找對應的 `/dev/input/event*` 裝置，並在裝置斷線（`ENODEV` / `OSError`）時進入重連等待迴圈。
  2. **Key Mapping State Machine**：純邏輯層，接收標準化的按鍵事件（鍵碼、press/release/repeat、時間戳），處理單鍵直通、組合鍵（modifier + key）、以及長按判定（例如 Back 短按 `Esc`、長按 `Ctrl+C`），輸出抽象的虛擬鍵盤動作序列。
  3. **Virtual Keyboard Sink (`UInput`)**：將抽象動作轉為真實的 `evdev.UInput` 事件，確保修飾鍵（如 `Ctrl`、`Alt`、`Shift`）按「先壓修飾鍵 → 壓主鍵 → 放主鍵 → 放修飾鍵」的順序送出並進行 `syn()` 同步。
- **裝置獨佔與清理**：啟動讀取時對目標裝置呼叫 `grab()`，於結束或例外離開時確保釋放所有已按下的虛擬按鍵並呼叫 `ungrab()`，避免修飾鍵卡死（stuck modifier）。
- **權限設定**：提供 `udev` 規則將 `18d1:9450` 與 `/dev/uinput` 權限開放給 `input` / `plugdev` 群組或目前登入使用者（`uaccess`）。

## Testing Decisions

- **測試哲學**：只測試外部可觀察行為（給定輸入事件序列與時間推進，驗證輸出的虛擬鍵盤按鍵序列），不測試內部私有狀態或實作細節。
- **最高測試接縫（Testing Seam）**：在「原始 `evdev` 輸入事件串流」與「`UInput` 虛擬鍵盤輸出」之間建立純介面邊界。測試時以模擬的事件串流（Fake Input Event Stream）與模擬時鐘注入 **Key Mapping State Machine**，並對 Fake `UInput` Sink 斷言輸出的按鍵序列（包含組合鍵順序、短按/長按門檻、斷線清理不卡鍵）。
- **涵蓋模組**：
  - Key Mapping State Machine（所有按鍵映射、語音鍵 `Ctrl+Alt+Space` 按住/放開、`Back` 短按 vs 長按、未定義按鍵忽略、釋放/重置時清掉殘留修飾鍵）
  - Device Matching 邏輯（依 VID/PID `18d1:9450` 與名稱過濾輸入裝置清單）
- **測試基準**：專案目前尚無既有測試，將以 Python 標準庫 `unittest`（或 `pytest`）建立首套單元測試。

## Out of Scope

- 不自行實作 BLE GATT ATVV 協定或 IMA-ADPCM 音訊解碼器（由 `b0o/ATVVoice` 負責）。
- 不實作語音辨識引擎或文字貼上邏輯（由 **Hex** 負責）。
- 不支援非 Linux 作業系統（macOS / Windows）或 X11 專屬工具（如 `xdotool`）。
- 不包含 GUI 設定介面（初期以設定檔／程式碼映射表與 CLI 為主）。

## Further Notes

- 偵測到本機 G9N9N 硬體版本為 `0x0110`，使用 `b0o/ATVVoice` 時需在真實主機環境實測藍牙休眠喚醒後的麥克風重連穩定度。
- 目前工作區尚未設定外部 Issue Tracker（如 GitHub Issues），本規格先行落地於 `docs/spec.md`。
