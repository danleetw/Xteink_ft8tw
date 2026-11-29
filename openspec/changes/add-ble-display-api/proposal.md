# Proposal

## Why

Xteink X3 是低耗電的電子紙裝置，但目前的韌體只能當閱讀器。我們要讓它同時成為通用的 BLE 外接顯示器：FT8TW 與任何第三方程式（手機、PC、Raspberry Pi、ESP32）都能依照公開文件把內容輸出到螢幕。

## What Changes

- Fork CrossPoint Reader（MIT），保留閱讀功能。
- 新增「外接顯示」模式：X3 作為 BLE peripheral（GATT server），由用戶端主動連線。
- 定義公開、有版本號的 BLE 顯示 API：查詢裝置能力、輸出文字行、傳送黑白點陣圖區塊、清除、更新畫面。
- 寫入內容前必須完成配對（螢幕顯示 passkey）。
- 提供 API 文件、Python 參考用戶端與範例。
- 顯示模式與藍牙翻頁器互斥；一般閱讀行為不變。

不在本次範圍：

- FT8TW App 端的 BLE 傳輸（協定驗證後，於 FT8TW repo 另開 change，引用本規格）。
- WiFi 傳輸、灰階、觸控或按鍵事件回傳給用戶端、X4 等其他機型。

## Capabilities

### New Capabilities

- `ble-display-protocol`: 用戶端可依賴的 BLE 介面，包含能力查詢、內容傳輸、畫面更新、錯誤回報與存取控制。
- `display-mode`: 裝置端外接顯示模式的行為，包含進入、離開、狀態畫面、與閱讀及翻頁器的關係、閒置省電。

### Modified Capabilities

（無。本專案尚無既有 spec。）

## Impact

- 韌體：CrossPoint 正式版 2.0.0（`42d58da`）與 `freeink-sdk`（`5e94fe7`），兩者皆 MIT。改動集中在新的 lib、新的畫面，以及 BLE build 設定。
- BLE 設定：目前只啟用 central、MTU 23；需啟用 peripheral 與 broadcaster，記憶體用量須重新量測。
- 工具：需安裝 PlatformIO（本機尚未安裝）。
- 裝置：需刷機；還原方式為寫回已驗證的 16MB 原廠備份。
- 上游：此功能超出 CrossPoint `SCOPE.md` 的閱讀重點，預期長期自行維護 fork。
