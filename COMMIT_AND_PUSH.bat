@echo off
cd /d "%~dp0"
set "msg="
set /p "msg=Commit message: "
if "%msg%"=="" set "msg=Update %date% %time%"

echo.
echo Adding all project files...
git add -A
if errorlevel 1 goto :fail

echo Committing...
git commit -m "%msg%"
if errorlevel 1 goto :fail

echo Pushing to GitHub...
git push origin main
if errorlevel 1 goto :fail

echo.
echo Done - everything is committed and pushed.
timeout /t 2 >nul
exit /b 0

:fail
echo.
echo [ERROR] Git operation failed. See the message above.
pause
exit /b 1
