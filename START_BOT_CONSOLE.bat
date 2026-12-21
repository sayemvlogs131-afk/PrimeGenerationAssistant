@echo off
title PrimeGenerationAssistantBot
cd /d "%~dp0"
set PIP_DISABLE_PIP_VERSION_CHECK=1
if not exist "logs" mkdir "logs"

echo ==========================================
echo   PRIME GENERATION ASSISTANT (CONSOLE)
echo ==========================================
echo.

if not exist ".venv\Scripts\python.exe" (
  echo [Setup] Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Python was not found. Install Python 3.12+ and check "Add to PATH".
    pause
    exit /b 1
  )
)

call ".venv\Scripts\activate.bat"
echo [Setup] Checking dependencies...
pip install -r requirements.txt --disable-pip-version-check
if errorlevel 1 (
  echo [ERROR] Dependency install failed.
  pause
  exit /b 1
)

echo.
echo [Run] Starting bot... (keep this window open)
echo [Info] To stop: double-click STOP_BOT.bat (or close this window)
echo.
python main.py
echo.
echo [Info] Bot process exited.
pause
