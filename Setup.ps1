param([string]$PythonPath = '')

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'tools\resolve_setup_python.ps1')
$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    $runtime = Resolve-SetupPython -PythonPath $PythonPath
    & $runtime -m venv (Join-Path $PSScriptRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the isolated Python environment.' }
}
if (-not (Test-SetupPythonCommand -Command $venvPython)) {
    throw 'The existing .venv needs 64-bit Python 3.12-3.13. Preserve it and create a new development checkout with Python 3.12 before retrying.'
}
& $venvPython -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency download failed. Check your internet connection and retry Setup.cmd.' }
& $venvPython -c "import tkinter; app = tkinter.Tk(); app.withdraw(); app.update(); app.destroy()"
if ($LASTEXITCODE -ne 0) { throw 'The Python Tk desktop interface could not initialize. Repair/reinstall Python 3.12 with Tcl/Tk support before continuing.' }
& $venvPython (Join-Path $PSScriptRoot 'setup_models.py')
if ($LASTEXITCODE -ne 0) { throw 'Model setup failed. No audio was uploaded. Run Setup.cmd again to retry.' }
& $venvPython -m pip freeze | Set-Content -LiteralPath (Join-Path $PSScriptRoot '.venv\installed-versions.txt')
Write-Host 'Ready. Double-click Start MeetingScribe.cmd.' -ForegroundColor Green
