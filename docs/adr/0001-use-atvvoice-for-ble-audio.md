# ADR-0001: 採用 b0o/ATVVoice 處理 G9N9N 的 BLE ATVV 音訊串流

- **狀態**：Accepted
- **日期**：2026-12-19

## 背景
G9N9N 遙控器的麥克風使用 Google 專有 BLE GATT 協定（ATVV）與 IMA-ADPCM 編碼，在 Linux 上無法直接被 BlueZ 與 PipeWire 識別為一般麥克風。尤其硬體版本 `0x0110` 在幀長與停止延遲上有特定時序需求。

## 決策
採用社群已驗證支援 G9N9N 的開源 Rust 背景服務 **`b0o/ATVVoice`** 來處理 BLE ATVV 連線、ADPCM 解碼與 PipeWire 虛擬麥克風註冊；本專案不自行重寫 BLE ATVV 協定堆疊。

## 影響
- **優點**：大幅降低開發與除錯風險，直接獲得穩定的 PipeWire 虛擬麥克風輸入源，並可搭配 systemd user service 常駐。
- **缺點**：系統需額外安裝與啟用 `atvvoice` 套件/服務作為前置依賴。
