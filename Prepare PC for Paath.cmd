@echo off
setlocal
title Prepare this PC for the Paath
echo.
echo Setting this PC up for a long Paath. These change the PLUGGED-IN power
echo settings only. Undo them later in Settings - System - Power.
echo.

set "FAILED="
call :run "Never sleep"                powercfg /change standby-timeout-ac 0
call :run "Never hibernate"            powercfg /change hibernate-timeout-ac 0
call :run "Never turn off the screen"  powercfg /change monitor-timeout-ac 0
call :run "Never turn off the disk"    powercfg /change disk-timeout-ac 0
call :run "Closing the lid does nothing" powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
rem USB selective suspend can power down the microphone receiver after a while.
call :run "Keep USB microphones powered" powercfg /setacvalueindex SCHEME_CURRENT 2a737441-1930-4402-8d77-b2bebba308a3 48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0
call :run "Apply the power plan"       powercfg /setactive SCHEME_CURRENT
call :run "Turn off the screen saver"  reg add "HKCU\Control Panel\Desktop" /v ScreenSaveActive /t REG_SZ /d 0 /f

echo.
powershell -NoProfile -Command "$b = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue; if ($b -and $b.BatteryStatus -ne 2) { Write-Host 'WARNING: the laptop is on battery. Plug in the charger now.' -ForegroundColor Yellow } else { Write-Host 'Power: plugged in (or no battery).' }"
echo.
echo Please also do these by hand:
echo   1. Settings - Windows Update - Pause updates (stops an overnight restart).
echo   2. Turn off Battery saver / Energy saver.
echo   3. In Edge: Settings - System and performance - turn off Efficiency mode
echo      and Sleeping tabs (or add 127.0.0.1 to "never put these sites to sleep").
echo   4. Turn off Focus / notifications so pop-ups do not cover the TV.
echo.
if defined FAILED (
    echo Some settings could not be changed. Right-click this file and choose
    echo "Run as administrator", or set them in Settings - System - Power.
) else (
    echo Done. Paath itself also keeps the PC awake while its window is open.
)
echo.
pause
exit /b 0

:run
set "LABEL=%~1"
shift
set "CMDLINE="
:collect
if "%~1"=="" goto execute
set "CMDLINE=%CMDLINE% %1"
shift
goto collect
:execute
%CMDLINE% >nul 2>&1
if errorlevel 1 (
    echo   [could not set] %LABEL%
    set "FAILED=1"
) else (
    echo   [ok] %LABEL%
)
exit /b 0
