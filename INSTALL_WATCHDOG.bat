@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0INSTALL_WATCHDOG.ps1"
if errorlevel 1 (
  echo.
  echo [ERROR] Could not install watchdog.
  pause
  exit /b 1
)
echo.
echo Watchdog installed. It will restart the bot automatically if it dies.
timeout /t 3 >nul
exit /b 0
