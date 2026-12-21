@echo off
cd /d "%~dp0"
if not exist "logs\bot.log" (
  echo No log file yet. Start the bot first.
  pause
  exit /b 0
)
echo Opening bot log...
start "" notepad "%~dp0logs\bot.log"
exit /b 0
