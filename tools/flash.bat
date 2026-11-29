@echo off
rem Safe backup, flash and restore for Xteink. Run "flash.bat -h" for the commands.
rem Needs Python with esptool 5:  python -m pip install "esptool>=5"
rem Set XTEINK_PYTHON to use another Python. Keep this file ASCII without a BOM.
setlocal
set "PY=%XTEINK_PYTHON%"
rem Search PATH only: a python.exe in the current folder must not be picked up.
if "%PY%"=="" for %%I in (python.exe) do set "PY=%%~$PATH:I"
if "%PY%"=="" (echo ERROR: python.exe is not on PATH.& exit /b 1)
"%PY%" "%~dp0xteink_flash.py" %*
exit /b %errorlevel%
