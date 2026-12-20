@echo off
setlocal
cd /d "%~dp0"
echo Opening Paath Recorder. Please keep this window open.
".venv-audio\Scripts\python.exe" -X utf8 recorder\server.py --open %*
if errorlevel 1 (
    if /i not "%~1"=="--check" pause
    exit /b 1
)
