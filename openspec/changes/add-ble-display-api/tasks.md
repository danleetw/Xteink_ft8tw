# Tasks

## 1. 建置與刷機基線

- [x] 1.1 安裝 PlatformIO，於 `firmware/` clone CrossPoint tag `2.0.0` 與 submodule，未修改即建置成功（`pio run` exit 0）
- [x] 1.2 在專案資料夾建 git repo 與 `.gitignore`（`*.bin`、`*.log`、`firmware/`），`git status` 看不到備份檔
- [x] 1.3 唯讀比對備份與裝置（`verify-flash` 或第二次完整讀取），app 與分割表一致，差異僅限 `nvs`／`spiffs`
- [x] 1.4 經使用者同意後刷入原版 CrossPoint，可開書，serial log 記錄面板型號與閒置 heap
- [x] 1.5 經使用者同意後寫回原廠備份，確認原廠韌體開機正常，把步驟寫入 `docs/flashing.md`

## 2. Spike（Go / No-Go）

- [x] 2.1 啟用 peripheral／broadcaster 與 MTU 247 的實驗 build，記錄 free heap 與最大區塊；同一 build 開書啟動翻頁器 BLE，確認不 abort 且章節可建立（無翻頁器則記錄為未驗證）
- [x] 2.2 用丟棄式 Python 腳本量測 52,272 bytes 傳輸時間與 passkey 配對（Windows），Android 以通用 BLE 工具驗證
- [x] 2.3 量測 Fast／Full 更新時間與 100 次更新後殘影
- [x] 2.4 對照 `design.md` 門檻寫成 `docs/spike-report.md`，由使用者決定是否繼續

## 3. 協定核心（TDD）

- [x] 3.1 撰寫 `docs/ble-protocol.md`（UUID、位元格式、文字方向與字格、像素位元順序、錯誤碼、RLE、CRC-32、範例 bytes），範例可直接當測試向量
- [x] 3.2 先寫 host 測試再實作指令解析與邊界驗證，非法輸入案例全部通過
- [x] 3.3 先寫測試再實作 RLE 解碼、CRC32、staging buffer 與傳輸狀態機（含中斷、忙碌、超過上限、CRC 失敗時 framebuffer 不變），覆蓋率 ≥ 80%

## 4. 韌體整合

- [x] 4.1 實作 NimBLE peripheral runtime 與配對限制，未配對寫入被拒（以用戶端驗證）
- [x] 4.2 實作文字寫入、驗證通過的區塊套用至 framebuffer 及 COMMIT，host 測試比對輸出像素
- [ ] 4.3 實作外接顯示畫面、選單入口、silent restart 切換、返回鍵離開，實機確認閱讀進度保留
- [x] 4.4 實作斷線標示、10 分鐘閒置休眠、清除配對，實機逐項驗證
- [ ] 4.5 確認離開後翻頁器行為不變（上游 BlePageTurner 測試通過，實機可翻頁；無翻頁器則記錄為未驗證）
- [x] 4.6 radio 啟用期間維持 CPU 全速，實機閒置與長時間更新後不斷線
- [ ] 4.7 實機確認橫向文字的方向（前方按鍵在右）與直向、橫向的行列數
- [x] 4.9 外接顯示休眠時間設定（10 分鐘／8 小時／永不）：host 測試通過、建置通過、翻譯檢查通過，實機確認選項顯示、重開機後保留、非 10 分鐘選項在閒置超過 10 分鐘後仍在廣播（8 小時到期不做實機等待）
- [x] 4.11 配對完成畫面（要求見 display-mode「配對完成畫面」）：先寫 host 測試、建置與翻譯檢查通過，實機確認配對後換成已配對畫面、重新連線不改畫面
- [x] 4.10 修正連線建立失敗後廣播資料變空（ESP-IDF 連線重試用 `ble_gap_adv_set_fields` 的資料重新廣播，NimBLE-Arduino 只設原始資料）：實機以短暫與中斷的連線重現腳本反覆測試，服務 UUID 持續存在
- [x] 4.8 實機以非整 byte 圖樣確認像素位元順序

## 5. 參考用戶端與文件

- [ ] 5.1 先寫測試再實作 Python 用戶端（`client/`，bleak），編碼結果符合協定測試向量
- [ ] 5.2 提供 `text`、`image`、`ft8_demo`（假資料每 15 秒更新）三個範例，實機執行成功
- [ ] 5.3 撰寫 README，由乾淨環境依文件步驟可完成配對並顯示文字

## 6. 整體驗證

- [ ] 6.1 連續執行 `ft8_demo` 2 小時，無當機或重開機，記錄電量變化
- [ ] 6.2 惡意輸入測試（隨機與超界封包）10,000 次不當機
- [ ] 6.3 code-review 與 security-review，修正後重跑測試

## Workflow follow-up

- `/opsx:verify add-ble-display-api`
- `/opsx:archive add-ble-display-api`
- 在 FT8TW repo 另開 change 實作 App 端 BLE 傳輸
