# Tasks

## 1. 協定與用戶端

- [x] 1.1 更新 `docs/ble-protocol.md` 為 1.2（Info 16 bytes、電量欄位、用戶端判斷方式、輪詢建議），範例 bytes 可直接當測試向量
- [x] 1.2 先寫測試再讓 Python 用戶端解析電量（次版號不足、長度 15、值 > 100 時為無讀值），`unittest` 全部通過

## 2. 韌體

- [x] 2.1 先寫 host 測試再讓 `lib/BleDisplay` 編碼 16 bytes 的 Info（0、100、255、101 以上），host 測試與 ASan／UBSan 通過
- [x] 2.2 HAL 新增回報成敗的電量讀取；外接顯示在廣播前與每 60 秒讀取，Info 讀取回呼回傳最新值；更新 `USER_GUIDE.md`；clang-format 通過
- [x] 2.3 依 firmware-handoff 完成 review 與最終建置，`default` build 成功且沒有新警告

## 3. 實機驗證

- [ ] 3.1 經使用者同意後刷入；以刷機前已配對的 PC 不重新配對讀到 16 bytes，電量與裝置主畫面一致（記錄兩者數值）
  - 2026-11-29 23:03，韌體 b49b2a05…：PC 移除舊配對後讀到 16 bytes、次版號 2、電量 100（USB 連接中）。同一連線讀 6 次（約 50 秒）值與長度不變，之後斷線，時間符合未驗證連線 60 秒逾時（推論）。刷機前 15 bytes 對照未取得。移除前 PC 連線約 1 秒即斷（推測裝置端已沒有 PC 的配對資料，未證實），因此「已配對用戶端免重配」未由 PC 確認。尚待與首頁電量比對。
- [x] 3.2 連線超過 2 分鐘、反覆讀取 Info 都回傳 16 bytes，期間畫面更新與按鍵事件正常，host task 堆疊剩餘記錄於 log
  - 2026-11-29 23:06～23:16，PC 重新配對、拔除 USB：Info 讀取 59 次皆 16 bytes，畫面更新 20 次皆 OK（末次 475 ms），按鍵事件 28 筆、漏收 0，未斷線；電量開始監看 351 秒後由 100 變 99。使用者要求提前結束。拔除 USB 故本段沒有 host task 堆疊 log（同韌體先前插 USB 時記錄 `hostStackFree=1900`），本項待補。
  - 2026-11-29 23:17～23:19，接回 USB：Info 讀取 13 次皆 16 bytes，電量 99 變 100，監看期間未斷線；裝置 log `hostStackFree=1900`，heap 穩定。這次監看前首頁顯示 99，與 23:06 那次最後讀到的值相同（供 3.1 比對）。
- [ ] 3.3 通知 FT8TW App 可以測試，記錄 Android 端顯示結果

## Workflow follow-up

- 封存順序：`add-ble-display-api` → `add-ble-button-events` → `add-ble-battery-level`。
