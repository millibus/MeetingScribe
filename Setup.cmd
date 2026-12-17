@echo off
cd /d "%~dp0"
echo MeetingScribe: one-time local setup
echo Downloads libraries and speech models. Does not upload recordings.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup.ps1" %*
if errorlevel 1 echo Setup did not finish. Read the error above before closing.
pause
