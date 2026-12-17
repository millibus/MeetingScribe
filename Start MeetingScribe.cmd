@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Missing .venv\Scripts\pythonw.exe.
    goto setup_needed
)
if not exist ".venv\Scripts\python.exe" (
    echo Missing .venv\Scripts\python.exe.
    goto setup_needed
)
".venv\Scripts\python.exe" -c "import importlib.util, sys; from core import models_ready; missing = [m for m in ('pyaudiowpatch', 'faster_whisper', 'scipy', 'sherpa_onnx', 'docx') if importlib.util.find_spec(m) is None]; missing and sys.exit('Missing Python packages: ' + ', '.join(missing)); models_ready() or sys.exit('Local speech models are missing.')"
if errorlevel 1 goto setup_needed
start "MeetingScribe" ".venv\Scripts\pythonw.exe" "%~dp0app.py"
exit /b
:setup_needed
echo First run Setup.cmd in this folder to install dependencies and local speech models.
pause
