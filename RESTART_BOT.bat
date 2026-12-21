@echo off
cd /d "%~dp0"
echo Restarting Prime Generation Assistant...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_bot.ps1"
timeout /t 2 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_bot.ps1"
echo Done.
timeout /t 2 >nul
exit /b 0
