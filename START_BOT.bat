@echo off
cd /d "%~dp0"
echo Starting Prime Generation Assistant in background...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_bot.ps1"
if errorlevel 1 (
  echo Failed to start. Check logs\startup.log
  pause
  exit /b 1
)
echo.
echo Bot is running in background.
echo - To STOP it:   double-click STOP_BOT.bat
echo - To RESTART:   double-click RESTART_BOT.bat
echo - Logs:         logs\bot.log
timeout /t 3 >nul
exit /b 0
