@echo off
setlocal
cd /d "%~dp0versions\paath-v2"
if exist "%~dp0.venv-audio\Scripts\python.exe" (
    "%~dp0.venv-audio\Scripts\python.exe" "%~dp0versions\paath-v2\paath.py" --open %*
    if errorlevel 1 pause
) else (
    call "%~dp0versions\paath-v2\Launch Paath.cmd" %*
)
