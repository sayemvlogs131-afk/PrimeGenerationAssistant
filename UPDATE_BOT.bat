@echo off
cd /d "%~dp0"
set "msg="
set /p "msg=Update message (press Enter for default): "
if "%msg%"=="" set "msg=Update bot"

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0APPLY_UPDATE.ps1" -Message "%msg%"
if errorlevel 1 (
  echo.
  echo [ERROR] Update failed. See the messages above.
  pause
  exit /b 1
)
echo.
echo Done - code pushed and bot restarted.
timeout /t 3 >nul
exit /b 0
