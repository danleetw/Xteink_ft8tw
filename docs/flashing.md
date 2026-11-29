# 刷機與還原（Xteink X3）

2026-11-28 實機演練通過：原版 CrossPoint 2.0.0 → 寫回原廠 16MB 備份 → 確認原廠正常 → 刷回 CrossPoint。工具為 esptool 5.3.1，指令在 PowerShell 於專案資料夾執行。

## 本機裝置

| 項目 | 值 |
|---|---|
| 晶片 | ESP32-C3 rev v0.4，MAC `xx:xx:xx:xx:xx:xx`，flash 16MB |
| 安全設定 | Secure Boot 停用、Flash Encryption 停用 |
| 面板 | UC8253 |
| 序列埠 | `VID_303A&PID_1001`（本次為 `COM11`，以裝置管理員為準） |

## 寫入前檢查

1. 取得使用者同意。
2. 裝置開機、USB 連接穩定、電量充足。演練時把休眠時間設為永不。
3. 核對備份 SHA-256 與 `.sha256` 相同、大小為 16,777,216 bytes。
4. 讀出目前的 `nvs`（唯讀），並確認 MAC 相符：

```powershell
esptool --chip esp32c3 --port COM11 --after no-reset read-flash 0x9000 0x5000 nvs_<時間>.bin
```

16MB 備份與讀出的 `nvs` 可能含 Wi-Fi 等個人資料，不得提交到任何 git repo。

## 寫回原廠

```powershell
esptool --chip esp32c3 --port COM11 --before no-reset --after no-reset write-flash `
  --flash-mode keep --flash-freq keep --flash-size keep `
  0x0 x3_<MAC>_full_16MB_verified.bin
```

- 本次耗時約 80 秒，期間不要拔線或按按鍵。
- 必須看到 `Hash of data verified.` 才重開機。
- 重開機後由使用者確認原廠畫面、開書與按鍵。序列埠 log 只能看到開機程式，之後 USB 連線會中斷。
- `nvs` 會回到備份當時（2026-11-27）的內容。SD 卡不受影響。

## 刷入原版 CrossPoint 2.0.0

使用 `baseline-2.0.0\` 保存的檔案（本機檔案，不在 git 內），先核對 `SHA256SUMS`：

```powershell
Set-Location <專案資料夾>\baseline-2.0.0
esptool --chip esp32c3 --port COM11 --after no-reset write-flash `
  0x0 bootloader.bin 0x8000 partitions.bin 0xe000 boot_app0.bin 0x10000 firmware.bin
```

**不要用 `firmware.factory.bin`**：它從 `0x0` 連續寫入，範圍包含 `nvs`（`0x9000`），會清掉裝置設定。

`firmware\.pio\build\default\` 只放最後一次建置的結果（可能是實驗版），不可當成原版來源。遺失 `baseline-2.0.0\` 時依 `docs/build.md` 建置，但要先在 `firmware\` 執行 `git checkout 2.0.0` 與 `git submodule update --init --recursive`。

## 用刷機工具

`tools\flash.bat`（說明在 `tools\README.txt`）依裝置 MAC 保存原廠備份與紀錄，沒有完好的原廠備份就不寫入。

```powershell
.\tools\flash.bat backup                 # 或 import <既有備份>
.\tools\flash.bat flash exit-build       # 刷入；flash final-build 退回上一版
.\tools\flash.bat restore                # 寫回原廠備份
.\tools\flash.bat status
```

這支工具尚未在實機上寫入過；`exit-build`、`final-build` 是自行建置後放置映像的資料夾。本文件其餘步驟是手動作法與 2026-11-28 的演練紀錄。

## 寫入中斷或失敗

1. 不要重開機，直接重跑同一個指令。
2. 若序列埠消失，重新插拔 USB。ESP32-C3 的 ROM 下載模式不在被寫入的 flash 內，本機未啟用 Secure Boot，預期可再次寫入（本次未實際測試中斷情境）。
3. USB 完全無法連線時，見 `firmware/docs/fix-bricked-xteink.md`（需拆機並使用 SPI 燒錄器，風險高，屬最後手段）。

## 重開機並接收 log

Windows 上用 pyserial 觸發重置時，改變 RTS 後必須再寫一次 DTR，訊號才會送出。
