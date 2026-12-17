@echo off
cd /d "%~dp0.."
echo MeetingScribe: local Windows installer rebuild and in-place update
echo Builds locally from tracked source outside the repository. Does not publish or upload recordings.
if "%~1"=="" (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Build-Update.ps1" -Pull
) else (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Build-Update.ps1" %*
)
set "UPDATE_EXIT=%ERRORLEVEL%"
if errorlevel 1 echo Update did not finish. Read the error above before closing.
pause
exit /b %UPDATE_EXIT%
