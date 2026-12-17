@echo off
cd /d "%~dp0"
echo MeetingScribe: local in-place source update
echo Updates code from Git and refreshes local dependencies if needed. Does not upload recordings.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Update.ps1" %*
if errorlevel 1 goto update_failed
exit /b 0
:update_failed
echo.
echo Update did not finish. Read the error above before closing.
pause
exit /b 1
