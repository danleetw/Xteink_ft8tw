# Proposal

## Why

外接顯示目前只能單向輸出，用戶端 App 無法知道使用者在裝置上按了什麼，也就無法做翻頁或切換顯示內容。把按鍵事件回傳給用戶端，App 就能在 Xteink 上實作多頁面的互動畫面（FT8TW 為第一個使用者）。

## What Changes

- 外接顯示模式中，上、下、左、右、確認、返回六個按鍵的事件透過新的 BLE characteristic 通知用戶端，區分短按與長按。
- 事件只送給已通過驗證配對的連線；沒有這樣的連線時丟棄，不排隊。
- 協定版本由 1.0 升為 **1.1**。既有指令與資料格式不變。
- **BREAKING**（裝置操作）：離開外接顯示模式由「按返回鍵」改為「長按返回鍵」；短按返回改為回傳給用戶端。返回鍵沒有長按事件。
- 「長按確認鍵清除配對」只在沒有已驗證的連線時有效；有連線時，長按確認回傳給用戶端。
- 畫面更新期間的按鍵不得遺漏。
- 裝置狀態畫面與使用手冊改為說明新的離開方式。
- 參考用戶端與協定文件加入按鍵事件。
- 完成並實機驗證後，通知 FT8TW App 的開發工作階段依 1.1 修改。

本變更取代 `add-ble-display-api` 提案中「按鍵事件回傳不在範圍內」的限制。

### 不在範圍內

- 電源鍵、組合鍵、連按次數、按下與放開的原始事件。
- 裝置端自行翻頁或快取多頁內容。
- FT8TW App 本身的修改（另一個專案）。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `ble-display-protocol`: 新增按鍵事件通知與協定 1.1。
- `display-mode`: 離開方式改為長按返回鍵；清除配對只在沒有已驗證連線時有效。

兩個 capability 由尚未封存的 `add-ble-display-api` 建立，因此該變更必須先封存。

## Impact

- 韌體（`feat/ble-display`）：`lib/BleDisplay`、`src/activities/display`、`lib/hal/HalDisplay`（開放既有的畫面等待掛鉤）、多語系字串、`USER_GUIDE.md`。
- 文件與用戶端：`docs/ble-protocol.md`、`client/xteink_display/`。
- 已配對的手機或電腦可能快取舊的服務清單，更新韌體後可能需要重新配對。
