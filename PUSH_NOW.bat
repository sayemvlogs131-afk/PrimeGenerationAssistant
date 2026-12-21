@echo off
cd /d "%~dp0"
echo Pushing latest commit to GitHub...
git push origin main
if errorlevel 1 (
  echo.
  echo [ERROR] Push failed. Check your internet connection and GitHub token.
  echo You can retry anytime by running this file again.
  pause
  exit /b 1
)
echo.
echo Done. GitHub is up to date.
timeout /t 2 >nul
exit /b 0
