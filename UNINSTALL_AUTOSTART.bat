@echo off
cd /d "%~dp0"
echo Removing auto-start...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall_autostart.ps1"
echo Done.
pause
