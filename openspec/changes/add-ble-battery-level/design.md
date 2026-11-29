# Design

## Context

動機與範圍見 `proposal.md`。目前狀況（讀程式碼所得）：

- Info 在啟動 BLE 服務時寫入一次，之後不變；長度固定 15 bytes。
- 外接顯示只支援 792×528 面板，即 X3。X3 的電量來自 I2C 電量計 BQ27220（650 mAh，沒有充電 IC）。
- `HalPowerManager::getBatteryPercentage()` 讀取失敗時回傳快取值，快取起始值是 0，無法分辨「0%」與「沒讀到」。SDK 有回報成敗的 `readPercentageChecked()`。
- BLE host task 的堆疊剩餘實測約 1.7～1.9 KB。
- NimBLE 的 `setValue` 先把長度歸零、之後才進入臨界區附加資料（依原始碼判讀，未實測）。主迴圈更新值的同時 host task 讀取，可能讀到空值。

## Goals / Non-Goals

**Goals:** 電量讀值可分辨「沒有讀值」；不改 GATT 服務清單；主迴圈與 host task 之間沒有資料競爭。

**Non-Goals:** 校正或平滑電量計讀值；在其他面板或 ADC 量電量的機型上回報電量。

## Decisions

- **放在 Info 尾端，不用 Battery Service。** 服務清單不變（避免用戶端重新配對），不佔訂閱儲存空間，且 255 能表達「沒有讀值」。代價是沒有通知、通用藍牙工具不會自動辨識。電量以分鐘為單位變化，輪詢足夠。
- **主迴圈讀電量，host task 只組 bytes。** 主迴圈進入模式時、之後每 60 秒讀一次，成功才寫入一個 atomic 位元組（起始 255）。Info 的讀取回呼用這個值組出 16 bytes 後設定，與 Status 的做法相同。不在讀取回呼裡做 I2C（堆疊小、會阻塞 BLE），也不由主迴圈呼叫 `setValue`（見上述競爭）。
- **HAL 新增回報成敗的讀取方法**，呼叫 `readPercentageChecked()`；沒有電量計的機型回報失敗。不改既有的 `getBatteryPercentage()`，畫面上的電量行為不變。
- **數值檢查放在 `lib/BleDisplay`**：編碼 Info 時超過 100 的值一律成為 255，可用 host 測試涵蓋。
- **讀取失敗保留上一次的值**，與裝置畫面一致。

## Risks / Trade-offs

- [電量計持續失效時用戶端看到舊值] → 接受；裝置畫面同樣如此。
- [準確度未知] → 只宣告與裝置畫面同源；實機比對一次。
- [任何連上的用戶端不需配對即可讀電量] → 與 Info 其他欄位一致，值的敏感度低。
- [「Read Using Characteristic UUID」可能拿到舊電量] → 接受（使用者 2026-11-29 同意）。NimBLE-Arduino 只在回應緩衝區非空時呼叫讀取回呼，此讀法不觸發（依原始碼判讀，未實測）；協定文件要求用一般讀取。
- [用戶端快取舊的 Info] → 協定文件要求每次重新向裝置讀取；實機以 PC 與 Android 確認。
- [「不需重新配對」是推論] → 實機以已配對的用戶端確認。

## Migration Plan

刷入新版即生效；舊用戶端忽略尾端 byte。退回時刷回 1.1 的映像（`final-build/firmware.bin`）。
