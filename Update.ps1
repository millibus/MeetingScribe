param(
    [string]$Branch = 'main',
    [string]$Remote = 'origin',
    [string]$PythonPath = '',
    [switch]$ForceReinstall,
    [switch]$NoLaunch
)

$ErrorActionPreference = 'Stop'

function Split-WindowsCommandLine {
    param([string]$CommandLine)
    $tokens = New-Object System.Collections.Generic.List[string]
    if ([string]::IsNullOrWhiteSpace($CommandLine)) {
        return $tokens.ToArray()
    }
    $current = New-Object System.Text.StringBuilder
    $inQuotes = $false
    $i = 0
    $length = $CommandLine.Length
    while ($i -lt $length) {
        $ch = $CommandLine[$i]
        if ($ch -eq '"') {
            if ($inQuotes -and ($i + 1) -lt $length -and $CommandLine[$i + 1] -eq '"') {
                [void]$current.Append('"')
                $i += 2
                continue
            }
            $inQuotes = -not $inQuotes
            $i += 1
            continue
        }
        if ([char]::IsWhiteSpace($ch) -and -not $inQuotes) {
            if ($current.Length -gt 0) {
                [void]$tokens.Add($current.ToString())
                [void]$current.Clear()
            }
            $i += 1
            continue
        }
        [void]$current.Append($ch)
        $i += 1
    }
    if ($current.Length -gt 0) {
        [void]$tokens.Add($current.ToString())
    }
    return $tokens.ToArray()
}

function Test-MeetingScribeProcess {
    param(
        [string]$Name,
        [string]$CommandLine,
        [string]$RepoRoot = ''
    )
    $exe = if ($null -eq $Name) { '' } else { $Name.Trim().ToLowerInvariant() }
    if ($exe -eq 'meetingscribe.exe' -or $exe -eq 'meetingscribe') {
        return $true
    }
    if ($exe -notmatch '^(pythonw?(3(\.\d+)?)?|pyw?)(\.exe)?$') {
        return $false
    }
    $tokens = @(Split-WindowsCommandLine -CommandLine $CommandLine)
    if ($tokens.Count -lt 2) {
        return $false
    }

    $scriptArg = $null
    $idx = 1
    while ($idx -lt $tokens.Count) {
        $token = $tokens[$idx]
        if ($token -ceq '--') {
            if (($idx + 1) -lt $tokens.Count) {
                $scriptArg = $tokens[$idx + 1]
            }
            break
        }
        if ($token -ceq '-c' -or $token -ceq '-m' -or $token.StartsWith('-c') -or $token.StartsWith('-m')) {
            return $false
        }
        if ($token -ceq '-W' -or $token -ceq '-X' -or $token -ceq '-Q') {
            $idx += 2
            continue
        }
        if ($token.StartsWith('-')) {
            $idx += 1
            continue
        }
        $scriptArg = $token
        break
    }

    if ([string]::IsNullOrWhiteSpace($scriptArg)) {
        return $false
    }
    $parts = @($scriptArg -split '[\\/]')
    $basename = $parts[$parts.Count - 1].ToLowerInvariant()
    if ($basename -ne 'app.py') {
        return $false
    }
    if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
        return $true
    }
    $isAbsolute = $scriptArg.StartsWith('/') -or $scriptArg.StartsWith('\') -or ($scriptArg -match '^[A-Za-z]:')
    if (-not $isAbsolute) {
        return $true
    }

    $normScript = $scriptArg.Replace('\', '/').TrimEnd('/').ToLowerInvariant()
    $normRepoApp = $RepoRoot.Replace('\', '/').TrimEnd('/').ToLowerInvariant() + '/app.py'
    if ($normScript -eq $normRepoApp) {
        return $true
    }
    return $normScript.Contains('meetingscribe')
}

function Find-RunningMeetingScribe {
    param(
        [object[]]$Processes = @(),
        [string]$RepoRoot = '',
        [int[]]$IgnoreProcessIds = @()
    )
    $found = New-Object System.Collections.Generic.List[object]
    foreach ($proc in $Processes) {
        if ($null -eq $proc) { continue }
        $procId = $proc.ProcessId
        if ($null -ne $procId -and ($IgnoreProcessIds -contains [int]$procId)) {
            continue
        }
        $procName = [string]$proc.Name
        $procCmd = if ($null -eq $proc.CommandLine) { '' } else { [string]$proc.CommandLine }
        if (Test-MeetingScribeProcess -Name $procName -CommandLine $procCmd -RepoRoot $RepoRoot) {
            [void]$found.Add([PSCustomObject]@{
                ProcessId   = $procId
                Name        = $procName
                CommandLine = $procCmd
            })
        }
    }
    return $found.ToArray()
}

function Assert-MeetingScribeNotRunning {
    param([string]$RepoRoot = $PSScriptRoot)
    $procs = @()
    try {
        $procs = @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop)
    } catch {
        try {
            $candidates = @(Get-Process -ErrorAction Stop | Where-Object {
                $_.ProcessName -in @('MeetingScribe', 'python', 'python3', 'pythonw')
            })
        } catch {
            throw "Could not verify whether MeetingScribe is running. Close MeetingScribe, then run Update.cmd again."
        }
        if ($candidates.Count -gt 0) {
            throw "MeetingScribe or a Python process is running. Close MeetingScribe and any other Python processes, then run Update.cmd again."
        }
        return
    }
    $running = @(Find-RunningMeetingScribe -Processes $procs -RepoRoot $RepoRoot -IgnoreProcessIds @($PID))
    if ($running.Count -gt 0) {
        $details = ($running | ForEach-Object {
            if ($null -ne $_.ProcessId) { "$($_.Name) (PID $($_.ProcessId))" } else { "$($_.Name)" }
        }) -join ', '
        throw "MeetingScribe is currently running ($details). Close MeetingScribe first so any active recording is saved safely, then run Update.cmd again."
    }
}

function Invoke-MeetingScribeUpdate {
    param(
        [string]$RepoRoot,
        [string]$Branch = 'main',
        [string]$Remote = 'origin',
        [string]$PythonPath = '',
        [switch]$ForceReinstall,
        [switch]$NoLaunch
    )

    Set-Location -LiteralPath $RepoRoot
    Assert-MeetingScribeNotRunning -RepoRoot $RepoRoot

    if (-not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) {
        throw 'Git was not found on PATH. Install Git for Windows and retry Update.cmd.'
    }

    $resolverScript = Join-Path $RepoRoot 'tools\resolve_setup_python.ps1'
    if (-not (Test-Path -LiteralPath $resolverScript -PathType Leaf)) {
        throw 'tools\resolve_setup_python.ps1 was not found in this checkout.'
    }
    . $resolverScript

    $venvDir = Join-Path $RepoRoot '.venv'
    $venvPython = Join-Path $venvDir 'Scripts\python.exe'
    $helperScript = Join-Path $RepoRoot 'tools\update_source.py'
    if (-not (Test-Path -LiteralPath $helperScript -PathType Leaf)) {
        throw 'tools\update_source.py was not found in this checkout.'
    }

    if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
        if (-not (Test-SetupPythonCommand -Command $venvPython)) {
            throw 'The existing .venv needs 64-bit Python 3.12-3.13. Preserve it and create a new development checkout with Python 3.12 before retrying.'
        }
        $helperPython = $venvPython
    } else {
        $helperPython = Resolve-SetupPython -PythonPath $PythonPath
    }

    & $helperPython -B $helperScript git-update --repo $RepoRoot --remote $Remote --branch $Branch
    if ($LASTEXITCODE -ne 0) {
        throw 'Git update stopped. No local files were overwritten.'
    }

    . $resolverScript

    $createdVenv = $false
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        $runtime = Resolve-SetupPython -PythonPath $PythonPath
        Write-Host 'Creating local .venv Python environment...'
        & $runtime -m venv $venvDir
        if ($LASTEXITCODE -ne 0) {
            throw 'Could not create the isolated Python environment.'
        }
        $createdVenv = $true
    }
    if (-not (Test-SetupPythonCommand -Command $venvPython)) {
        throw 'The existing .venv needs 64-bit Python 3.12-3.13. Preserve it and create a new development checkout with Python 3.12 before retrying.'
    }

    $depArgs = @('-B', $helperScript, 'check-deps', '--repo', $RepoRoot, '--venv', $venvDir)
    if ($ForceReinstall -or $createdVenv) {
        $depArgs += '--force'
    }
    & $venvPython @depArgs
    $depExit = $LASTEXITCODE
    if ($depExit -eq 2) {
        Write-Host 'Installing Python dependencies from requirements.txt...'
        & $venvPython -m pip install -r (Join-Path $RepoRoot 'requirements.txt')
        if ($LASTEXITCODE -ne 0) {
            throw 'Dependency update failed. Check your internet connection and retry Update.cmd.'
        }
        & $venvPython -c "import tkinter; app = tkinter.Tk(); app.withdraw(); app.update(); app.destroy()"
        if ($LASTEXITCODE -ne 0) {
            throw 'The Python Tk desktop interface could not initialize. Repair/reinstall Python 3.12 with Tcl/Tk support before continuing.'
        }
        & $venvPython -B $helperScript record-deps --repo $RepoRoot --venv $venvDir
        if ($LASTEXITCODE -ne 0) {
            throw 'Could not record the dependency hash inside .venv.'
        }
    } elseif ($depExit -ne 0) {
        throw 'Could not check Python dependency status.'
    }

    & $venvPython -B -c "import sys; from core import models_ready; sys.exit(0 if models_ready() else 2)"
    $modelExit = $LASTEXITCODE
    if ($modelExit -eq 2) {
        Write-Host 'Local speech models are missing or incomplete. Running setup_models.py...'
        & $venvPython (Join-Path $RepoRoot 'setup_models.py')
        if ($LASTEXITCODE -ne 0) {
            throw 'Model setup failed. No audio was uploaded. Run Update.cmd again to retry.'
        }
    } elseif ($modelExit -ne 0) {
        throw 'Could not verify local speech model status.'
    } else {
        Write-Host 'Local speech models are ready.'
    }

    if (-not $NoLaunch) {
        $launcher = Join-Path $RepoRoot 'Start MeetingScribe.cmd'
        if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) {
            throw 'Start MeetingScribe.cmd was not found in this checkout.'
        }
        Write-Host 'Update complete. Starting MeetingScribe...' -ForegroundColor Green
        Start-Process -FilePath $launcher -WorkingDirectory $RepoRoot
    } else {
        Write-Host 'Update complete. Run Start MeetingScribe.cmd when ready.' -ForegroundColor Green
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    Invoke-MeetingScribeUpdate `
        -RepoRoot $PSScriptRoot `
        -Branch $Branch `
        -Remote $Remote `
        -PythonPath $PythonPath `
        -ForceReinstall:$ForceReinstall `
        -NoLaunch:$NoLaunch
}
