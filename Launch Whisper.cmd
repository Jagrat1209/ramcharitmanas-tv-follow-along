@echo off
setlocal
cd /d "%~dp0"

set "PAATH_WHISPER=%~dp0audio-tools\whisper\Release"
set "PAATH_MODEL=%~dp0audio-tools\ggml-base-q5_1.bin"
if not exist "%PAATH_WHISPER%\whisper-server.exe" goto missing
if not exist "%PAATH_MODEL%" goto missing

cd /d "%PAATH_WHISPER%"
"%PAATH_WHISPER%\whisper-server.exe" --host 127.0.0.1 --port 8767 -m "%PAATH_MODEL%" -l hi --threads 4 --audio-ctx 256 --no-fallback --no-gpu
set "PAATH_WHISPER_EXIT=%errorlevel%"
if not "%PAATH_WHISPER_EXIT%"=="0" pause
exit /b %PAATH_WHISPER_EXIT%

:missing
echo The local Whisper executable or multilingual model is missing.
echo Follow the Windows audio setup in README.md.
pause
exit /b 1
