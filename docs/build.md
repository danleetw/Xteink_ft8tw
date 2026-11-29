# 建置韌體（Windows）

含藍牙外接顯示的韌體在 [https://github.com/danleetw/crosspoint-reader](https://github.com/danleetw/crosspoint-reader) 的 `feat/ble-display` 分支；未修改的原版是上游的 `2.0.0` 標籤。

下列版本資訊與基線數值是 2026-11-27 以未修改的原版驗證的。CrossPoint `2.0.0`（`42d58da`）、`freeink-sdk` `5e94fe7`、pioarduino core 6.1.19、Python 3.13。

## 注意事項

- **用 PowerShell，不要用 Git Bash**：ESP-IDF 工具安裝程式遇到 `MSYSTEM` 環境變數會拒絕執行（`MSys/Mingw is not supported`）。
- **工具目錄要短**：本機未啟用 Windows long paths，預設的 `~\.platformio` 解壓時超過 260 字元，所以用 `C:\pio`。
- 內層 penv 的 core 要固定在 6.1.19（比照上游 CI）。

## 首次安裝

```powershell
python -m venv $HOME\.venvs\xteink-pio
$P = "$HOME\.venvs\xteink-pio\Scripts"
& $P\python.exe -m pip install -U https://github.com/pioarduino/platformio-core/archive/refs/tags/v6.1.19.zip `
  "littlefs-python>=0.16.0" "fatfs-ng>=0.1.14" "pyyaml>=6.0.2" "rich-click>=1.8.6" "zopfli>=0.2.2" `
  "intelhex>=2.3.0" "rich>=14.0.0" "urllib3<2" "cryptography>=45.0.3" "certifi>=2025.8.3" "ecdsa>=0.19.1" `
  "bitstring>=4.3.1" "reedsolo>=1.5.3,<1.8" "esp-idf-size>=2.0.0" "esp-coredump>=1.14.0" `
  uv pillow pyserial fonttools freetype-py colorama

git clone --branch feat/ble-display https://github.com/danleetw/crosspoint-reader.git firmware
git -C firmware submodule update --init --recursive --depth 1
```

## 建置

```powershell
Remove-Item Env:MSYSTEM -ErrorAction SilentlyContinue
$env:PYTHONUTF8 = '1'
$env:PLATFORMIO_CORE_DIR = 'C:\pio'
$P = "$HOME\.venvs\xteink-pio\Scripts"
$env:PATH = "$P;$env:PATH"
Set-Location <專案資料夾>\firmware
& $P\pio.exe pkg install -e default
& $P\uv.exe pip install --python C:\pio\penv\Scripts\python.exe https://github.com/pioarduino/platformio-core/archive/refs/tags/v6.1.19.zip
& $P\pio.exe run -e default
```

產出在 `firmware\.pio\build\default\`。

## 基線（未修改的 2.0.0）

| 項目 | 數值 |
|---|---|
| `firmware.bin` | 5,587,008 bytes |
| Flash | 85.0%（5,572,487 / 6,553,600） |
| 靜態 RAM | 20.4%（66,720 / 327,680） |

## 未驗證事項

上面的「首次安裝＋建置」流程尚未在乾淨環境從頭跑過一次。實際上套件第一次是從 Git Bash 安裝到 `~\.platformio`（失敗並刪除），之後才改成 `C:\pio` 並用 PowerShell 建置成功。
