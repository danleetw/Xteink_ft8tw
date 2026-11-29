# Proposal

## Why

用戶端 App 看不到 Xteink 還剩多少電，使用者只能離開外接顯示模式才能確認。FT8TW 要在它的外接顯示畫面上方顯示 X3 本身的電量百分比，需要裝置透過 BLE 提供這個值。

## What Changes

- 裝置資訊（Info）由 15 bytes 增為 16 bytes，新增的尾端 byte 是電量百分比 0～100，255 代表讀不到。
- 裝置在外接顯示模式中約每 60 秒更新一次電量；用戶端以重新讀取 Info 取得新值，沒有通知。
- 協定版本由 1.1 升為 **1.2**。既有 15 bytes、指令、資料、Status 與按鍵事件不變。
- 參考用戶端與協定文件加入電量欄位。
- 完成並實機驗證後，通知 FT8TW App 的開發工作階段。

### 不在範圍內

- 標準 Battery Service（0x180F）與任何電量通知。這會改變 GATT 服務清單，並讓訂閱儲存空間在 4 個配對時用滿。
- 充電中狀態、電壓、剩餘時間。
- 在裝置的外接顯示畫面上顯示電量。
- FT8TW App 本身的修改（另一個專案）。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `ble-display-protocol`: 裝置資訊加入電量百分比；協定版本 1.2。

此 capability 由尚未封存的 `add-ble-display-api` 建立，並由 `add-ble-button-events` 修改，因此封存順序必須是 `add-ble-display-api` → `add-ble-button-events` → 本變更。

## Impact

- 韌體（`feat/ble-display`）：`lib/BleDisplay`、`src/activities/display`、`lib/hal/HalPowerManager`、`USER_GUIDE.md`。
- 文件與用戶端：`docs/ble-protocol.md`、`client/xteink_display/`。
- GATT 服務清單不變，預期已配對的用戶端不需要重新配對（需實機確認）。
- 只認得 1.0／1.1 的用戶端必須忽略 Info 尾端多出的 bytes（協定文件已如此規定）。
