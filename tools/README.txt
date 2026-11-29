Xteink 刷機工具（tools\flash.bat）
=================================

沒有完好的原廠備份，工具不會寫入裝置。


事前準備
--------
  1. 安裝 Python，再安裝 esptool：  python -m pip install "esptool>=5"
     （要用別的 Python 時，設定環境變數 XTEINK_PYTHON）
     (XTEINK_PYTHON -> python.exe)
  2. 用 USB 傳輸線連接裝置（只能充電的線不行），裝置開機，電量充足。
  3. 關閉所有佔用序列埠的程式（例如 serial monitor）。


第一次使用（裝置還是原廠韌體）
-----------------------------
  .\tools\flash.bat backup
      讀出整顆 flash，和裝置內容比對，記下裝置 MAC 與檔案 SHA-256。
      完成後請把備份另外複製一份保存。

  .\tools\flash.bat flash <映像資料夾>
      檢查通過後刷入。

裝置已經刷過、但手上有以前做的原廠備份：
  .\tools\flash.bat import <備份檔>
      備份旁邊要有 SHA-256 檔（<備份檔>.sha256，或同名的 .sha256）。


指令
----
  backup              備份整顆 flash
  import <檔案>       納入既有的完整備份
  flash <資料夾>      刷入韌體
  restore             把原廠備份寫回裝置
  confirm-restore     還原後確認開機正常，記錄「已實際還原過」
  status              列出裝置、備份與紀錄（不需要接裝置）

  只接一台裝置時會自動找序列埠，否則加 --port COM11。
  flash、restore 會要求輸入 YES；加 --yes 可略過。


映像資料夾要有四個檔案
---------------------
  bootloader.bin    寫到 0x0
  partitions.bin    寫到 0x8000
  boot_app0.bin     寫到 0xe000
  firmware.bin      寫到 0x10000

  前兩個和 firmware.bin 由韌體建置產生（.pio\build\default\），
  boot_app0.bin 在 PlatformIO 的 framework-arduinoespressif32\tools\partitions\。
  不要用 firmware.factory.bin。


刷機前的檢查
------------
  1. Secure Boot 與 Flash Encryption 必須是停用。
  2. 這台裝置（依 MAC）有原廠備份，檔案存在，大小與 SHA-256 和紀錄相同。
  3. bootloader.bin 與 firmware.bin 通過 esptool 的完整性與晶片型號檢查。
  4. 寫入範圍不會蓋到裝置設定區等資料分區，firmware 放得進應用分區。
  5. 只寫入和裝置內容不同的檔案，寫入前先備份裝置設定區（NVS）。


紀錄放在哪裡
-----------
  backups\<MAC>\manifest.json    裝置資料、備份清單、刷機與還原紀錄
  backups\<MAC>\original.bin     原廠備份（不會被覆蓋）
  backups\<MAC>\nvs_*.bin        每次刷機前的設定區備份

  backups\ 不在 git 內。裡面有 Wi-Fi 等個人資料，不要分享。


限制
----
  - 「已與裝置比對」代表備份和裝置內容一致，不保證寫回去一定能開機。
    只有實際還原過並確認正常，才能確定。
  - 工具只能認出含 CrossPoint 的改裝韌體；其他改裝韌體會被當成原廠。
  - 匯入的備份沒有和裝置比對，也無法證明來自這台裝置。
  - 目標裝置是 Xteink X3（ESP32-C3），這支工具尚未在實機上寫入過。


失敗時
------
  - 寫入中斷：不要重開機，直接再執行同一個指令。仍然失敗時執行 restore。
  - 序列埠消失：重新插拔 USB 後再試。
  - 備份、查看或取消後裝置沒有畫面反應：按電源鍵或重新插拔 USB 開機。
  - 其他情況看 docs\flashing.md。


映像從哪裡來
------------
  本專案不提供映像檔。依 docs\build.md 建置後，把上面四個檔案放進
  一個資料夾（下面以 exit-build 為例）。建議保留上一版的資料夾以便退回。

目前狀態
--------
  這支工具只做過模擬測試，尚未實際寫入任何裝置。
