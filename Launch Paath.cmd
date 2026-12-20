@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0.venv-audio\Scripts\python.exe" (
    "%~dp0.venv-audio\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1
    if not errorlevel 1 (
        "%~dp0.venv-audio\Scripts\python.exe" "%~dp0paath.py" --open %*
        goto finished
    )
)

for /f "delims=" %%P in ('where.exe py.exe 2^>nul') do (
    if /i not "%%~dpP"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" (
        "%%P" -3 -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1
        if not errorlevel 1 (
            "%%P" -3 "%~dp0paath.py" --open %*
            goto finished
        )
    )
)

for /f "delims=" %%P in ('where.exe python.exe 2^>nul') do (
    if /i not "%%~dpP"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" (
        "%%P" -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1
        if not errorlevel 1 (
            "%%P" "%~dp0paath.py" --open %*
            goto finished
        )
    )
)

echo Python 3.8 or later is needed. Install Python for Windows with Python on PATH.
pause
exit /b 1

:finished
if errorlevel 1 (
    pause
    exit /b 1
)
