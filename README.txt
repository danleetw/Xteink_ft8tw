Xteink X3 藍牙外接顯示
=====================

讓 Xteink X3 電子書閱讀器保留看書功能，同時提供公開的藍牙（BLE）介面，
讓其他軟體（例如 FT8TW Android App）把 X3 當外接螢幕使用。
韌體以開源的 CrossPoint Reader 2.0.0 為基礎修改，原始碼在：
  https://github.com/danleetw/crosspoint-reader（分支 feat/ble-display）
非官方版本，與 Xteink 及 CrossPoint 專案沒有隸屬關係。


功能
----
- 外接顯示模式：文字（直向 528x792 或橫向 792x528）與黑白圖片。
- 配對時裝置顯示六位數配對碼，未配對不能寫入畫面。
- 六個按鍵的短按與長按回傳給用戶端（協定 1.1；返回鍵只回傳短按）。
- 回報裝置電量（協定 1.2）。
- 外接顯示的休眠時間：10 分鐘、8 小時、永不。
- 繁體中文介面（需要中文閱讀字型，例如 NotoSansTC 放在 SD 卡）。


目前狀態（2026-11-30）
---------------------
- 協定 1.1、繁體中文介面、協定 1.2（電量）與「離開外接顯示後回到設定 - 連線」
  已在一台 X3 上使用；電量已用電腦驗證，Android 端與免重新配對尚未驗證。
- 刷機工具 tools\flash.bat 只做過模擬測試，尚未實際寫入任何裝置。
- 尚未驗證：藍牙翻頁器行為與閱讀進度保留、橫向方向；沒有做過模糊測試與安全審查。
- 完整的未完成項目列在各 openspec change 的 tasks.md。


資料夾
------
  README.txt     本檔案
  docs\          文件
                   ble-protocol.md  藍牙協定規格（開發用戶端請看這份）
                   build.md         韌體建置方法
                   flashing.md      刷機與還原原廠
                   spike-report.md  早期可行性實驗結果
  client\        Python 參考用戶端、範例與測試
  openspec\      需求、設計與工作清單（changes\ 底下）
  tools\         備份、刷機、還原工具 flash.bat 與說明 README.txt
  backups\       各裝置的原廠備份與刷機紀錄（不在 git 內）
  firmware\      韌體原始碼（另行 clone 到這裡，見 docs\build.md）
  fonts\         SD 卡中文字型（不在 git 內）
  *-build\       建置出的韌體映像（不在 git 內）
  baseline-2.0.0\ 未修改的 CrossPoint 2.0.0（不在 git 內）

本專案不提供韌體映像檔，需依 docs\build.md 自行建置。


使用 X3 的外接顯示
------------------
  1. 在 X3 上進入「設定 - 連線 - 外接顯示」。
  2. 從電腦或手機連線，第一次需輸入螢幕上的配對碼。
  3. 長按返回鍵 1 秒再放開即可離開。
  清除配對：沒有裝置連線時，在外接顯示畫面長按確認鍵。


從電腦測試（Windows）
--------------------
  安裝一次（在專案根目錄的 PowerShell 執行）：
    python -m venv $HOME\.venvs\xteink-client
    & $HOME\.venvs\xteink-client\Scripts\python.exe -m pip install bleak pillow

  X3 進入外接顯示後：
    cd client
    $py = "$HOME\.venvs\xteink-client\Scripts\python.exe"
    & $py device_check.py pair          第一次配對（要輸入配對碼）
    & $py device_check.py info          讀裝置資訊
    & $py device_check.py portrait      顯示直向文字
    & $py examples\buttons.py           用按鍵翻頁的範例

  不需要裝置的單元測試：
    & $py -B -m unittest discover -s tests


建置與刷機
----------
  建置：docs\build.md
  刷機：tools\README.txt（先備份原廠韌體，工具才會刷機）
  還原原廠：docs\flashing.md


注意事項
--------
- 刷機有風險，請先備份原廠韌體；自行承擔後果。
- 任何寫入裝置的動作都要先經過裝置擁有者同意。
- 原廠 16MB 備份與 NVS 備份含個人資料，不要分享，也不要放進 git。
- 韌體 repo 有自己的規則，修改前先讀 firmware\AGENTS.md。


授權
----
本專案自行撰寫的程式與文件採 MIT（見 LICENSE）。
client\spike\firmware-spike.patch 含 CrossPoint（MIT）的程式內容，見 NOTICE。
韌體連結了 GPL 授權的 wolfSSL，散布韌體映像時必須依 GPL 提供完整原始碼。
