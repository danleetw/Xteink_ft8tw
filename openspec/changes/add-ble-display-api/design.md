# Design

## Context

動機見 `proposal.md`。以下來自原始碼閱讀（以 2.0.0 複查分割表、BLE 設定、`RadioPolicy.h`、silent restart 與螢幕尺寸），**尚未實機量測**。

| 事實 | 出處 |
|---|---|
| BLE 只啟用 central，`MAX_CONNECTIONS=1`，MTU 23 | `platformio.ini` `[ble_page_turner]` |
| X3 的 BLE stack 約 49–51 KB（central-only 量測值） | `lib/BlePageTurner/src/RadioPolicy.h` |
| 建立章節前會停掉藍牙 | `EpubReaderActivity::makeRoomForChapterBuild` |
| 螢幕 792×528，單一 framebuffer 52,272 bytes | `FreeInkDisplay.h`、build flag `EINK_DISPLAY_SINGLE_BUFFER_MODE` |
| X3 有兩種面板：UC8253 與較新的 UC8279d，開機偵測 | `XteinkDetect.h` |
| 兩個 X3 driver 的 header 未覆寫 `displayWindow`，預設退回整面 Fast 更新 | `PanelDriver.h` |
| CrossPoint app 分割 0x640000，本機原廠分割 0x770000，配置不同 | `partitions.csv`、本機備份 |
| 本機 Secure Boot 與 Flash Encryption 皆停用 | `esptool get-security-info` |

## Goals / Non-Goals

**Goals:** 第三方只看文件即可輸出到螢幕；改動集中以便跟進上游；協定邏輯可在 PC 上測試。

**Non-Goals:** 提升 e-ink 更新速度；BLE 承載 HTTP；同時閱讀與外接顯示；多用戶端。

## Decisions

### 1. X3 作為 peripheral
任何手機、PC、Pi 都能當 central，第三方整合門檻最低。替代方案「手機開 GATT server」可沿用現有 central 設定，但每個用戶端都得支援廣播，因此不採用。代價是啟用 peripheral 與 broadcaster，增加 flash 與 RAM。

### 2. 模式切換以重開機完成
進出顯示模式沿用上游 silent restart 機制（`main.cpp` 的 `silentRestartTo`：RTC 旗標加 `ESP.restart()`，開機後直達目的畫面），需新增一個顯示模式目標；讓 NimBLE 只以單一角色初始化一次，避免同一次開機內 deinit/init 的穩定性風險（社群 fork 回報 C3 上可能當機），也取得乾淨的 heap。替代方案為執行期切換角色。

### 3. GATT 介面 v1.0
Service `c5f34260-2034-4708-b64d-74686bd28be8`；characteristic 沿用同一 base，第一段依序為 `c5f34261`（Info）、`c5f34262`（Command）、`c5f34263`（Data）、`c5f34264`（Status）。

| Characteristic | 屬性 | 內容 |
|---|---|---|
| Info | read | 版本、寬高、格式 bitmask、最大內容大小、文字行列數 |
| Command | write（需回應、需驗證配對） | `ver, opcode, seq, payload` |
| Data | write without response（需驗證配對） | `offset(u32) + bytes` |
| Status | read, notify | `seq, result, detail`，不超過 20 bytes |

Opcode：`TEXT`（orientation, start_row, 以換行分隔的 UTF-8 內容）、`BEGIN_BITMAP`（x, y, w, h, encoding, length, crc32）、`END_BITMAP`（驗證並套用）、`COMMIT`（fast/full）、`CLEAR`、`ABORT`。多位元組欄位一律 little-endian。位元格式、錯誤碼與 RLE 定義寫在 `docs/ble-protocol.md`，作為唯一的 wire 格式文件。

x 與 w 限定 8 的倍數（見規格），避免逐位元搬移。

座標為面板原生橫向（792×528）。實機確認：原生 (0,0) 在直握（前方按鍵在下）時位於右上角，x 朝下、y 朝左（見 `docs/spike-report.md`）。`docs/ble-protocol.md` 需寫明此方向。

### 4. 文字與點陣圖並存
文字指令讓簡單用戶端約 1 KB 就能畫一頁解碼列表；點陣圖讓進階用戶端自由排版。只做點陣圖會讓每個第三方都需要繪圖函式庫。中文需用點陣圖。

文字方向由每個 `TEXT` 指令指定（使用者決定，2026-11-28）：直向對應上游 `GfxRenderer::Portrait` 的轉換（緩衝 x = py、y = 527 − px，已實機確認），橫向即面板原生座標（按鍵在右為推算，第 4 階段實機確認）。固定字格 12×24 讓行列數不依賴字型量測、欄位能對齊；內嵌 Spleen 12×24（BSD-2-Clause）的可列印 ASCII，約 4.5 KB flash。替代方案是沿用內建比例字型，欄位無法對齊且行寬不固定。

點陣圖不隨方向旋轉，由用戶端處理，裝置端不做逐像素轉換。資料只接受依序傳送，以單一計數即可驗證完整性。

通知在中斷重連後曾被截斷（見 `docs/spike-report.md`），因此 Status 同時可讀取且限制長度。

radio 啟用的整段期間須維持 CPU 全速（比照上游翻頁器的 `holdsCpu`）。假設依據：spike 中低功耗狀態下 `NimBLEDevice::init` 當住，連線中也在短暫降頻後 2 秒斷線（見 `docs/spike-report.md`），尚待修正版韌體確認。不用 `HalPowerManager::Lock` 長期持有，它只允許一個持有者，render task 也會取用。

### 5. 有上限的 staging buffer
接收中的區塊先放入固定大小的緩衝（暫定 8 KB，即 Info 回報的單塊上限）。結束時驗證 CRC32，RLE 先試解一次確認大小，全部通過才寫入唯一的 framebuffer，因此壞資料不會污染畫面。未壓縮整幅畫面約需 7 個區塊。替代方案：直接串流寫入 framebuffer（省 RAM，但 X3 整面刷新會把半成品顯示出來）；另配 52 KB 緩衝（RAM 不足）。

### 6. 傳輸參數
協商 MTU 到 247。這些 sdkconfig 是整個 build 共用，也會改變翻頁器的記憶體用量（上游記錄過啟動後只剩約 22 KB 時 abort），需一併量測。MTU 23 時整幅畫面約需 2,600 次以上寫入，無法實用。msys 緩衝數量依量測調整。

### 7. 程式分層
`lib/BleDisplay/`：純 C++ 核心（解析、驗證、RLE、CRC、狀態機、文字繪製、顯示用戶端的 bond 清單）。裝置端 runtime（NimBLE glue）與畫面在 `src/activities/display/`。核心不依賴硬體，host 測試以 `lib/BleDisplay/test/Makefile`（g++、GoogleTest、gcov）執行；本機沒有 CMake，因此未接入上游的 CMake 測試。畫面為獨立 activity。CRC32 在核心自帶，不重用 `NearbyTransfer`。

- 文字繪製（含字型資料，約 4.5 KB）是核心內的純函式，與 NimBLE 分離，可在 host 比對像素。
- `Session` 的所有呼叫以短時間的鎖串接。指令在 NimBLE 回呼當下處理（用戶端收到回應後可能立刻送 Data，延後處理會遺失資料）；面板更新期間（最長約 1.7 秒）不持鎖，由 busy 狀態擋下內容指令。裝置自行更新狀態標示時同樣要進入 busy，否則更新途中改寫 framebuffer 會讓面板的差分基準與實際畫面不一致。
- 只有面板為 792×528、framebuffer 為 52,272 bytes 時才啟用顯示模式（X4 的格式不同）。

### 8. 安全
LE Secure Connections only、bonding、裝置顯示 passkey（display only）。寫入屬性要求 encrypted + authenticated。

NimBLE bond store 共 4 筆，與翻頁器共用。store 滿時只淘汰本模式建立的顯示用戶端（最舊者），不移除目前選用的翻頁器；未經 passkey 驗證的配對不得淘汰任何紀錄。已知風險：NimBLE 2.5.1 在已配對位址重新要求配對時會先刪除舊 bond，沒有可否決的 hook。

離開模式回到設定「連線」頁，即進入前的畫面（使用者要求，2026-11-29，取代 2026-11-28 的回首頁）。仍不直接開書：關閉書本不會清除上次的路徑，可能打開使用者已離開的書。設定頁以放開返回鍵作為返回，而離開手勢在按住滿 1 秒時就成立，因此重開機前先等所有按鍵放開並穩定 50 ms（讀值未去彈跳，同一組 ADC 按鍵也可能互相遮蔽），上限 10 秒以免按鍵卡住時無法離開（超過上限仍按住時，之後放開會讓設定頁退回設定分類清單）。

閒置休眠時間是顯示模式專用的設定（使用者要求，2026-11-28）：10 分鐘、8 小時、永不。不沿用系統的自動休眠時間，因為它以 u8 分鐘儲存（放不下 8 小時），且使用者對閱讀與外接顯示的需求不同。代價：本模式 radio 與 CPU 全速運作，選永不時閒置也持續耗電，耗電量未量測。

廣播資料需同時交給 `ble_gap_adv_set_fields()`（2026-11-28 實機發現並修正）：sdkconfig 開啟 `CONFIG_BT_NIMBLE_ENABLE_CONN_REATTEMPT`，連線建立失敗時 ESP host 自行用該函式記住的欄位重新廣播，而 NimBLE-Arduino 只設原始資料，結果廣播變空、用戶端找不到服務 UUID，直到重新進入模式。不關閉重試設定，以免改變翻頁器（central）的行為。修正後 54 輪短暫與中斷連線未再出現；某些連線中斷後廣播仍會暫停最長約 7 秒才恢復。

### 9. 程式碼位置
Fork 放在 專案資料夾下的 `firmware\`（獨立 git repo）。專案資料夾另建 git repo 管理 `openspec/`、`docs/`、`client/`，其 `.gitignore` 排除 `*.bin`、`*.log`、`firmware/`。16MB 備份含 NVS，不得進入任何 git repo。

### Go / No-Go 門檻（spike 驗證，暫定）

| 指標 | 門檻 |
|---|---|
| peripheral 啟動且有 framebuffer 時的 free heap／最大區塊 | ≥ 30 KB／≥ 16 KB |
| 同一 build 在開書狀態啟動翻頁器 BLE | 不 abort、可翻頁、章節可建立 |
| 整幅未壓縮點陣圖傳輸時間（Windows 與 Android） | ≤ 5 秒 |
| Fast 更新時間 | ≤ 2 秒 |
| 連續 100 次 fast 更新 | 殘影可接受（使用者判定），或可用定期 full 更新解決 |

任一不過即停下來與使用者討論，不繼續實作。翻頁器項目不過時，備案是兩個 OTA slot 各放一份不同 sdkconfig 的 image。

## Risks / Trade-offs

- [X3 沒有區域刷新] → 區域指令只節省傳輸量，畫面仍整面更新；文件需明說。
- [RAM 不足] → 顯示模式不載入書本；spike 先量。
- [Windows 的 passkey 配對支援有限] → spike 以實際 Python 用戶端驗證，必要時文件要求先用系統設定配對。
- [手機同時用藍牙連電台] → 在後續 FT8TW change 實測。
- [上游更新頻繁] → 固定 commit，改動集中在新檔案。
- [刷機失敗] → 先演練寫回原廠備份。

## Migration Plan

0. 唯讀比對現有備份與裝置內容（`verify-flash` 或第二次完整讀取；`nvs`、`spiffs` 可能有正常差異）。
1. 以 PlatformIO 刷入**未修改**的 CrossPoint（寫入 bootloader、分割表與 app）。
2. 還原：`esptool write-flash 0x0 <verified backup>.bin`，開機確認原廠功能正常。
3. 演練通過後再刷自訂韌體。

每次刷機前需使用者同意。

## Open Questions

- （已解決，2026-11-28）本機面板偵測為 UC8253（開機 log `X3 stock probe VER=FF FF FF -> UC8253`）。原版 2.0.0 首頁 free heap 148,544、MaxAlloc 114,676；開 EPUB 並建章節期間 Min Free 曾降到 22,848。以上為未裝中文字型時的數值。啟用 NotoSansTC 後（同日）：閱讀中取樣 free 約 115,000–123,000；回首頁閒置 free 120,864、MaxAlloc 98,292，該次開機 Min Free 69,404。spike 的 A/B 比較以後者為基線。
