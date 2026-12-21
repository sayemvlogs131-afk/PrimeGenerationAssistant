@echo off
cd /d "%~dp0"
echo Installing auto-start (runs at Windows logon)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_autostart.ps1"
if errorlevel 1 (
  echo.
  echo Failed to install auto-start. Try right-click ^> Run as administrator.
  pause
  exit /b 1
)
echo.
echo Done. The bot will auto-start when you log into Windows.
echo It waits 20 seconds after logon, then runs in background.
echo Use UNINSTALL_AUTOSTART.bat to remove it.
pause
