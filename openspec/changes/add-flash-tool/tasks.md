## 1. 工具

- [x] 1.1 先寫測試（模擬 esptool 與裝置），涵蓋規格各情境
- [x] 1.2 實作 `tools\xteink_flash.py`，測試通過且涵蓋率 ≥ 80%
- [x] 1.3 `flash.bat` 改為轉交參數；補齊 `exit-build\`、`final-build\` 的四個檔案
- [x] 1.4 更新 `tools\README.txt`、`README.txt`、`docs\flashing.md`

## 2. 實機

- [ ] 2.1 唯讀：匯入既有原廠備份、查看狀態
- [ ] 2.2 唯讀：對現有裝置執行 `backup`（應判定為非原廠）
- [ ] 2.3 徵得同意後以 `flash` 刷入一次
- [ ] 2.4 徵得同意後以 `restore` 還原並刷回，回報開機結果
