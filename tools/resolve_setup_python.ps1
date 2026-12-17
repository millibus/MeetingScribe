function Test-SetupPythonCommand {
    param([string]$Command, [string[]]$Arguments = @())
    $probe = Join-Path $PSScriptRoot 'check_setup_python.py'
    try {
        $result = & $Command @Arguments $probe 2>$null
        if ($LASTEXITCODE -eq 0 -and $result) {
            $executable = $result | ConvertFrom-Json
            if ($executable -is [string] -and (Test-Path -LiteralPath $executable -PathType Leaf)) {
                return $executable
            }
        }
    } catch {
    }
    return $null
}

function Resolve-SetupPython {
    param([string]$PythonPath = '')
    if ($PythonPath) {
        if (Test-Path -LiteralPath $PythonPath -PathType Leaf) {
            $resolved = Test-SetupPythonCommand -Command $PythonPath
            if ($resolved) { return $resolved }
        }
        throw 'The supplied PythonPath must point to a working 64-bit Python 3.12-3.13 interpreter.'
    }

    $launcher = Get-Command py -CommandType Application -ErrorAction SilentlyContinue
    $python = Get-Command python -CommandType Application -ErrorAction SilentlyContinue
    if ($launcher) {
        $resolved = Test-SetupPythonCommand -Command $launcher.Source -Arguments @('-3.12')
        if ($resolved) { return $resolved }
    }
    if ($python) {
        $resolved = Test-SetupPythonCommand -Command $python.Source
        if ($resolved) { return $resolved }
    }
    if ($launcher) {
        foreach ($version in @('-3.13')) {
            $resolved = Test-SetupPythonCommand -Command $launcher.Source -Arguments @($version)
            if ($resolved) { return $resolved }
        }
    }
    throw 'No compatible 64-bit Python was found. Install Python 3.12 with Tcl/Tk, or run Setup.ps1 -PythonPath with its full python.exe path.'
}
