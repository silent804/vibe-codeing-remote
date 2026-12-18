# ADR-0005: 採用 Debian (.deb) 發行套件與 GitHub Releases 自動化發布

- **狀態**：Accepted
- **日期**：2026-12-19

## 背景
目前安裝需執行多個腳本並依賴 `python3-venv`、`gcc`、`python3-dev` 現場編譯 `evdev`，對一般 Linux 桌面使用者門檻過高，也不利於版本更新與完整移除（uninstall）。

## 決策
1. **主要發行格式（Ubuntu / Debian `.deb`）**：
   - 提供可重複建置 `.deb` 套件的打包腳本（`scripts/build-deb.sh`）。
   - `.deb` 直接透過 APT 宣告系統依賴（`python3`、`python3-evdev`、`python3-gi`、`gir1.2-ayatanaappindicator3-0.1`、`libnotify-bin`、`pipewire-bin`），免除使用者端安裝 `gcc` 與編譯 C 擴充套件。
   - 套件內建安裝 `/lib/udev/rules.d/60-g9n9n-remote.rules`、`/usr/lib/systemd/user/*.service`、`/usr/share/applications/g9n9n-remote-ui.desktop` 與執行檔。
2. **一鍵安裝／移除腳本（跨發行版備案）**：
   - 保留並強化 `scripts/install.sh` 與新增 `scripts/uninstall.sh`，讓非 Debian 系或從原始碼安裝的使用者也能完整安裝與乾淨移除。
   - 第一次啟動 Control Center 或執行安裝器時，若偵測到尚未安裝 `b0o/ATVVoice`，引導或一鍵下載對應架構的官方釋出二進位檔至 `~/.local/bin/atvvoice`。
3. **CI/CD 發布流程（GitHub Actions）**：
   - 建立 `.github/workflows/release.yml`：推送版號 tag（如 `v*`）時自動執行單元測試、建置 `.deb` 套件並上傳至 GitHub Releases。
