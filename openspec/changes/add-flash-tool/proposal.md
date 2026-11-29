## Why

現在的 `tools\flash.bat` 寫死一台裝置的 MAC 與映像路徑，也不確認有沒有可用的原廠備份。公開給別人使用後，刷機前沒有備份的人可能永遠回不到原廠韌體。

## What Changes

- 新增刷機工具：備份整顆 flash、匯入既有備份、檢查通過才刷機、寫回原廠、列出紀錄。
- 依裝置 MAC 分開保存備份與紀錄（本機 `backups\`，不進 git）。
- `flash.bat` 改為呼叫該工具。**BREAKING**：原本的 `flash.bat new|rollback` 改為 `flash.bat flash <映像資料夾>`。

## Capabilities

### New Capabilities
- `flash-tool`: 在電腦端安全地備份、刷入與還原 Xteink 韌體。

### Modified Capabilities

無。

## Impact

`tools\`（新增 Python 程式與測試）、`tools\README.txt`、`README.txt`、`docs\flashing.md`、`.gitignore`。需要 Python 與 `esptool` 5。韌體與藍牙協定不受影響。
