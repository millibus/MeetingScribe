<#
.SYNOPSIS
Build the MeetingScribe Windows installer in isolated staging and optionally
launch it to update an existing installation in place.

.DESCRIPTION
Automates the docs/PREVIEW-BUILD.md build recipe locally on Windows x64:
- Refuses to proceed while MeetingScribe.exe is running (never force-closes it).
- Optionally runs a safe fast-forward git pull (-Pull) when the tree is clean.
- Stages ONLY Git-tracked files (git ls-files) into an empty directory strictly
  outside the Git repository checkout.
- Auto-discovers validated local speech models from -ModelsDir, repo models/,
  or an existing installed MeetingScribe directory.
- Runs PyInstaller with staged packaging/MeetingScribe.spec, runs staged
  packaging/prepare_payload.py (enforcing model SHA-256 hashes and blocking
  PyAV/copied MSVC runtimes), and compiles staged packaging/installer.nsi.
- Writes the unsigned local installer outside the repository, prints SHA-256
  hashes, and launches the installer interactively unless -BuildOnly is set.
#>
param(
    [switch]$Pull,
    [string]$Branch = 'main',
    [switch]$BuildOnly,
    [switch]$KeepStaging,
    [string]$PythonPath = '',
    [string]$ModelsDir = '',
    [string]$StageRoot = '',
    [string]$OutputDir = '',
    [string]$PreviousPayload = '',
    [string]$MakeNsisPath = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RequiredModelFiles = @(
    'ready.json',
    'segmentation.onnx',
    'embedding.onnx',
    'segmentation-LICENSE',
    'segmentation-README.md',
    'whisper\model.bin',
    'whisper\config.json',
    'whisper\tokenizer.json',
    'whisper\vocabulary.txt'
)

function Get-NormalizedFullPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    $psResolved = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    $full = [System.IO.Path]::GetFullPath($psResolved)
    if ($full.Length -gt 3) {
        $full = $full.TrimEnd('\', '/')
    }
    return $full
}

function Test-PathInsideDirectory {
    param(
        [Parameter(Mandatory = $true)][string]$CandidatePath,
        [Parameter(Mandatory = $true)][string]$RootPath
    )
    $candidate = Get-NormalizedFullPath -Path $CandidatePath
    $root = Get-NormalizedFullPath -Path $RootPath
    if ($candidate -ieq $root) {
        return $true
    }
    $prefix = $root
    if (-not $prefix.EndsWith([System.IO.Path]::DirectorySeparatorChar)) {
        $prefix += [System.IO.Path]::DirectorySeparatorChar
    }
    if ($candidate.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $true
    }
    if (Test-Path -LiteralPath $CandidatePath) {
        $resolved = Get-NormalizedFullPath -Path (Resolve-Path -LiteralPath $CandidatePath).ProviderPath
        if ($resolved -ieq $root -or $resolved.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $true
        }
    }
    return $false
}

function Assert-OutsideRepo {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$Label
    )
    if (Test-PathInsideDirectory -CandidatePath $Path -RootPath $RepoRoot) {
        throw "$Label must be strictly outside the Git repository ($RepoRoot). Refusing to write inside the source checkout: $Path"
    }
}

function Assert-MeetingScribeNotRunning {
    $running = @(Get-Process -Name 'MeetingScribe' -ErrorAction SilentlyContinue)
    if ($running.Count -gt 0) {
        throw 'MeetingScribe.exe is currently running. Finish any active recording or processing, close MeetingScribe, and run this script again. This helper never force-closes MeetingScribe.'
    }
}

function Get-InstalledMeetingScribeDirs {
    $dirs = @()
    $regPath = 'HKCU:\Software\MeetingScribe'
    if (Test-Path -LiteralPath $regPath) {
        try {
            $props = Get-ItemProperty -LiteralPath $regPath -Name 'InstallDir' -ErrorAction SilentlyContinue
            if ($null -ne $props -and -not [string]::IsNullOrWhiteSpace($props.InstallDir)) {
                $dirs += $props.InstallDir
            }
        } catch {
        }
    }
    $localAppData = [Environment]::GetEnvironmentVariable('LOCALAPPDATA')
    if (-not [string]::IsNullOrWhiteSpace($localAppData)) {
        $defaultDir = Join-Path $localAppData 'Programs\MeetingScribe'
        if ($dirs -notcontains $defaultDir) {
            $dirs += $defaultDir
        }
    }
    return $dirs
}

function Test-ModelsDirectory {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        return $false
    }
    foreach ($rel in $RequiredModelFiles) {
        if (-not (Test-Path -LiteralPath (Join-Path $Path $rel) -PathType Leaf)) {
            return $false
        }
    }
    try {
        $manifest = Get-Content -LiteralPath (Join-Path $Path 'ready.json') -Raw | ConvertFrom-Json
        if ($null -eq $manifest -or $null -eq $manifest.downloaded_file_hashes) {
            return $false
        }
    } catch {
        return $false
    }
    return $true
}

function Resolve-ModelsDirectory {
    param(
        [string]$ExplicitModelsDir,
        [Parameter(Mandatory = $true)][string]$RepoRoot
    )
    if (-not [string]::IsNullOrWhiteSpace($ExplicitModelsDir)) {
        $resolved = Get-NormalizedFullPath -Path $ExplicitModelsDir
        if (-not (Test-ModelsDirectory -Path $resolved)) {
            throw "Supplied -ModelsDir is missing required validated model files (ready.json, segmentation.onnx, embedding.onnx, whisper\model.bin, licenses): $resolved"
        }
        return $resolved
    }

    $candidates = @()
    $candidates += (Join-Path $RepoRoot 'models')
    foreach ($installDir in (Get-InstalledMeetingScribeDirs)) {
        $candidates += (Join-Path $installDir 'models')
    }

    $checked = @()
    foreach ($candidate in $candidates) {
        $checked += $candidate
        if (Test-ModelsDirectory -Path $candidate) {
            return (Get-NormalizedFullPath -Path $candidate)
        }
    }

    throw ("Could not find validated local speech models. Checked: " + ($checked -join '; ') +
        ". Run Setup.cmd / setup_models.py first, or pass -ModelsDir with your local models folder.")
}

function Resolve-BuildPython {
    param(
        [string]$ExplicitPythonPath,
        [Parameter(Mandatory = $true)][string]$RepoRoot
    )
    . (Join-Path $RepoRoot 'tools\resolve_setup_python.ps1')

    $pythonExe = $null
    if (-not [string]::IsNullOrWhiteSpace($ExplicitPythonPath)) {
        $pythonExe = Resolve-SetupPython -PythonPath $ExplicitPythonPath
    } else {
        $venvPython = Join-Path $RepoRoot '.venv\Scripts\python.exe'
        if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
            $pythonExe = Test-SetupPythonCommand -Command $venvPython
            if (-not $pythonExe) {
                throw 'The existing .venv interpreter does not pass the 64-bit Python 3.12-3.13 check. Repair/recreate .venv with Python 3.12 x64 or pass -PythonPath.'
            }
        } else {
            $pythonExe = Resolve-SetupPython
        }
    }

    $probeCode = @"
import importlib.util, json
required_build = ['PyInstaller', 'pefile']
required_runtime = ['tkinter', '_tkinter', 'faster_whisper', 'sherpa_onnx', 'ctranslate2', 'pyaudiowpatch', 'docx', 'scipy', 'numpy']
missing_build = [m for m in required_build if importlib.util.find_spec(m) is None]
missing_runtime = [m for m in required_runtime if importlib.util.find_spec(m) is None]
print(json.dumps({'build': missing_build, 'runtime': missing_runtime}))
"@
    $probeRaw = & $pythonExe -c $probeCode
    if ($LASTEXITCODE -ne 0 -or -not $probeRaw) {
        throw "Failed to inspect Python packages in: $pythonExe"
    }
    $probe = $probeRaw | ConvertFrom-Json
    $missingBuild = @($probe.build | Where-Object { $_ })
    $missingRuntime = @($probe.runtime | Where-Object { $_ })
    if ($missingRuntime.Count -gt 0) {
        throw ("Missing runtime Python packages in ${pythonExe}: " + ($missingRuntime -join ', ') +
            '. Run Setup.cmd (or install requirements.txt into a 64-bit Python 3.12 with Tcl/Tk) before building.')
    }
    if ($missingBuild.Count -gt 0) {
        throw ("Missing packaging tools in ${pythonExe}: " + ($missingBuild -join ', ') +
            '. Install them with: & "' + $pythonExe + '" -m pip install pyinstaller pefile')
    }
    return $pythonExe
}

function Resolve-MakeNsis {
    param([string]$ExplicitPath)
    if (-not [string]::IsNullOrWhiteSpace($ExplicitPath)) {
        if (-not (Test-Path -LiteralPath $ExplicitPath -PathType Leaf)) {
            throw "Supplied -MakeNsisPath does not exist: $ExplicitPath"
        }
        return (Get-NormalizedFullPath -Path $ExplicitPath)
    }

    foreach ($cmdName in @('makensis.exe', 'makensis')) {
        $cmd = Get-Command $cmdName -CommandType Application -ErrorAction SilentlyContinue
        if ($null -ne $cmd -and (Test-Path -LiteralPath $cmd.Source -PathType Leaf)) {
            return $cmd.Source
        }
    }

    $candidates = @()
    $pf86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
    $pf = [Environment]::GetEnvironmentVariable('ProgramFiles')
    $localAppData = [Environment]::GetEnvironmentVariable('LOCALAPPDATA')
    if (-not [string]::IsNullOrWhiteSpace($pf86)) {
        $candidates += (Join-Path $pf86 'NSIS\makensis.exe')
    }
    if (-not [string]::IsNullOrWhiteSpace($pf)) {
        $candidates += (Join-Path $pf 'NSIS\makensis.exe')
    }
    if (-not [string]::IsNullOrWhiteSpace($localAppData)) {
        $candidates += (Join-Path $localAppData 'Programs\NSIS\makensis.exe')
        $ebCache = Join-Path $localAppData 'electron-builder\Cache\nsis'
        if (Test-Path -LiteralPath $ebCache -PathType Container) {
            $cached = @(Get-ChildItem -LiteralPath $ebCache -Directory -ErrorAction SilentlyContinue |
                Sort-Object Name -Descending |
                ForEach-Object { Join-Path $_.FullName 'makensis.exe' })
            $candidates += $cached
        }
    }

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return (Get-NormalizedFullPath -Path $candidate)
        }
    }

    throw 'NSIS compiler (makensis.exe) was not found on PATH or in standard Program Files locations. Install NSIS 3.x or pass -MakeNsisPath "C:\Path\To\makensis.exe".'
}

Assert-MeetingScribeNotRunning

$repoRoot = Get-NormalizedFullPath -Path (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).ProviderPath
$gitCmd = Get-Command git -CommandType Application -ErrorAction SilentlyContinue
if ($null -eq $gitCmd) {
    throw 'Git was not found on PATH. Install Git for Windows before running this script.'
}
$insideWorkTree = ''
try {
    $insideWorkTree = (& git -C $repoRoot rev-parse --is-inside-work-tree 2>$null)
} catch {
    $insideWorkTree = ''
}
if ($LASTEXITCODE -ne 0 -or ([string]$insideWorkTree).Trim() -ne 'true') {
    throw "Not a valid Git worktree: $repoRoot"
}

if ($Pull) {
    $porcelain = @(& git -C $repoRoot status --porcelain | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($LASTEXITCODE -ne 0) {
        throw 'Failed to inspect Git status.'
    }
    if ($porcelain.Count -gt 0) {
        throw 'Refusing to run -Pull because the working tree has uncommitted changes. Commit, stash, or revert your local changes first (this script never runs git reset --hard or git clean).'
    }
    $currentBranch = ([string](& git -C $repoRoot rev-parse --abbrev-ref HEAD)).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($currentBranch)) {
        throw 'Failed to determine current Git branch.'
    }
    if ($currentBranch -ne $Branch) {
        throw "Refusing to run -Pull because the checkout is on '$currentBranch' instead of '$Branch'. Switch to '$Branch' manually or pass -Branch '$currentBranch'."
    }
    Write-Host "Fetching origin and fast-forwarding '$Branch'..." -ForegroundColor Cyan
    & git -C $repoRoot fetch origin
    if ($LASTEXITCODE -ne 0) {
        throw 'git fetch origin failed. Check your network connection or GitHub credentials.'
    }
    & git -C $repoRoot pull --ff-only origin $Branch
    if ($LASTEXITCODE -ne 0) {
        throw "git pull --ff-only origin $Branch failed. Resolve branch divergence manually before retrying."
    }
}

$shortCommit = ([string](& git -C $repoRoot rev-parse --short HEAD)).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($shortCommit)) {
    throw 'Failed to determine current Git commit.'
}
$fullCommit = ([string](& git -C $repoRoot rev-parse HEAD)).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($fullCommit)) {
    throw 'Failed to determine full Git commit hash.'
}
$rawTrackedDiff = @(& git -C $repoRoot diff --name-only HEAD)
if ($LASTEXITCODE -ne 0) {
    throw 'Failed to inspect tracked Git working tree changes.'
}
$trackedDiff = @($rawTrackedDiff | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
$hasTrackedEdits = ($trackedDiff.Count -gt 0)

if ([string]::IsNullOrWhiteSpace($StageRoot)) {
    $stageBase = Get-NormalizedFullPath -Path ([System.IO.Path]::GetTempPath())
} else {
    $stageBase = Get-NormalizedFullPath -Path $StageRoot
}
Assert-OutsideRepo -Path $stageBase -RepoRoot $repoRoot -Label 'StageRoot'

if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $localAppData = [Environment]::GetEnvironmentVariable('LOCALAPPDATA')
    if ([string]::IsNullOrWhiteSpace($localAppData)) {
        throw 'LOCALAPPDATA is not set. Specify -OutputDir outside the repository.'
    }
    $resolvedOutputDir = Get-NormalizedFullPath -Path (Join-Path $localAppData 'MeetingScribe\Builds')
} else {
    $resolvedOutputDir = Get-NormalizedFullPath -Path $OutputDir
}
Assert-OutsideRepo -Path $resolvedOutputDir -RepoRoot $repoRoot -Label 'OutputDir'

$pythonExe = Resolve-BuildPython -ExplicitPythonPath $PythonPath -RepoRoot $repoRoot
$resolvedModelsDir = Resolve-ModelsDirectory -ExplicitModelsDir $ModelsDir -RepoRoot $repoRoot
$makensisExe = Resolve-MakeNsis -ExplicitPath $MakeNsisPath

$prevPayloadResolved = ''
if (-not [string]::IsNullOrWhiteSpace($PreviousPayload)) {
    $prevPayloadResolved = Get-NormalizedFullPath -Path $PreviousPayload
    if (-not (Test-Path -LiteralPath (Join-Path $prevPayloadResolved 'MeetingScribe.exe') -PathType Leaf)) {
        throw "PreviousPayload must point to a built MeetingScribe folder containing MeetingScribe.exe: $prevPayloadResolved"
    }
}

Write-Host "Source commit : $fullCommit" -ForegroundColor Cyan
if ($hasTrackedEdits) {
    Write-Host 'Note          : working tree has uncommitted edits to tracked files.' -ForegroundColor Yellow
}
Write-Host "Python        : $pythonExe"
Write-Host "Models source : $resolvedModelsDir"
Write-Host "NSIS compiler : $makensisExe"
Write-Host "Output folder : $resolvedOutputDir"

$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$runId = [guid]::NewGuid().ToString('N').Substring(0, 8)
$stageDir = Join-Path $stageBase "MeetingScribe-Build-$timestamp-$runId"
Assert-OutsideRepo -Path $stageDir -RepoRoot $repoRoot -Label 'Staging directory'

$stageSource = Join-Path $stageDir 'source'
$stageDist = Join-Path $stageDir 'dist'
$stageWork = Join-Path $stageDir 'build'

try {
    Write-Host "Staging build : $stageDir"
    New-Item -ItemType Directory -Path $stageSource -Force | Out-Null

    $trackedFiles = @(& git -C $repoRoot -c core.quotePath=false ls-files)
    if ($LASTEXITCODE -ne 0 -or $trackedFiles.Count -eq 0) {
        throw 'Could not enumerate Git-tracked files via git ls-files.'
    }
    foreach ($rel in $trackedFiles) {
        if ([string]::IsNullOrWhiteSpace($rel)) { continue }
        $relWin = $rel -replace '/', '\'
        $srcFile = Join-Path $repoRoot $relWin
        if (-not (Test-Path -LiteralPath $srcFile -PathType Leaf)) {
            throw "Git-tracked file is missing from working tree: $rel"
        }
        $dstFile = Join-Path $stageSource $relWin
        $dstParent = Split-Path -Parent $dstFile
        if (-not (Test-Path -LiteralPath $dstParent)) {
            New-Item -ItemType Directory -Path $dstParent -Force | Out-Null
        }
        Copy-Item -LiteralPath $srcFile -Destination $dstFile -Force
    }
    Write-Host "Staged $($trackedFiles.Count) Git-tracked source files."

    $stageModels = Join-Path $stageSource 'models'
    foreach ($rel in $RequiredModelFiles) {
        $srcModel = Join-Path $resolvedModelsDir $rel
        $dstModel = Join-Path $stageModels $rel
        $dstParent = Split-Path -Parent $dstModel
        if (-not (Test-Path -LiteralPath $dstParent)) {
            New-Item -ItemType Directory -Path $dstParent -Force | Out-Null
        }
        Copy-Item -LiteralPath $srcModel -Destination $dstModel -Force
    }
    Write-Host 'Staged explicit local speech model files.'

    $stagedSpec = Join-Path $stageSource 'packaging\MeetingScribe.spec'
    Write-Host 'Running PyInstaller in isolated staging...' -ForegroundColor Cyan
    & $pythonExe -m PyInstaller --noconfirm --clean --distpath $stageDist --workpath $stageWork $stagedSpec
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }

    $payloadDir = Join-Path $stageDist 'MeetingScribe'
    $stagedPrepare = Join-Path $stageSource 'packaging\prepare_payload.py'
    $prepareArgs = @($stagedPrepare, $payloadDir)
    if ($prevPayloadResolved) {
        $prepareArgs += $prevPayloadResolved
    }
    Write-Host 'Preparing and validating installer payload...' -ForegroundColor Cyan
    & $pythonExe @prepareArgs
    if ($LASTEXITCODE -ne 0) {
        throw "packaging/prepare_payload.py failed with exit code $LASTEXITCODE."
    }

    $versionNshPath = Join-Path $stageSource 'packaging\version.nsh'
    $versionText = Get-Content -LiteralPath $versionNshPath -Raw
    $appVersion = 'unknown'
    if ($versionText -match '!define\s+APP_VERSION\s+"([^"]+)"') {
        $appVersion = $Matches[1]
    }
    $safeVersion = $appVersion -replace '[^A-Za-z0-9._-]', '-'
    $dirtySuffix = ''
    if ($hasTrackedEdits) {
        $dirtySuffix = '-dirty'
    }

    New-Item -ItemType Directory -Path $resolvedOutputDir -Force | Out-Null
    $installerName = "MeetingScribe-Setup-$safeVersion-$shortCommit$dirtySuffix.exe"
    $installerPath = Join-Path $resolvedOutputDir $installerName

    $stagedNsi = Join-Path $stageSource 'packaging\installer.nsi'
    Write-Host 'Compiling NSIS installer...' -ForegroundColor Cyan
    & $makensisExe "/DPAYLOAD=$payloadDir" "/DOUTPUT=$installerPath" $stagedNsi
    if ($LASTEXITCODE -ne 0) {
        throw "NSIS makensis failed with exit code $LASTEXITCODE."
    }
    if (-not (Test-Path -LiteralPath $installerPath -PathType Leaf)) {
        throw "NSIS completed without creating expected installer: $installerPath"
    }

    $installerHash = (Get-FileHash -LiteralPath $installerPath -Algorithm SHA256).Hash
    $exePath = Join-Path $payloadDir 'MeetingScribe.exe'
    $exeHash = (Get-FileHash -LiteralPath $exePath -Algorithm SHA256).Hash

    Write-Host ''
    Write-Host 'Local Windows installer build succeeded.' -ForegroundColor Green
    Write-Host "Version           : $appVersion"
    Write-Host "Source commit     : $fullCommit"
    Write-Host "Installer path    : $installerPath"
    Write-Host "Installer SHA-256 : $installerHash"
    Write-Host "App EXE SHA-256   : $exeHash"
    Write-Host 'Note: This installer is local and unsigned. It has not been published, signed, or hardware-verified.'
    Write-Host 'Your settings and recordings in Local AppData\MeetingScribe are preserved during installation.'

    if ($BuildOnly) {
        Write-Host 'Build-only mode (-BuildOnly): installer was not launched.' -ForegroundColor Yellow
    } else {
        Assert-MeetingScribeNotRunning
        Write-Host ''
        Write-Host 'Launching the installer so you can complete the in-place update...' -ForegroundColor Cyan
        $installerProc = Start-Process -FilePath $installerPath -PassThru -Wait
        if ($installerProc.ExitCode -eq 2) {
            throw "Installer was cancelled before completion (exit code 2). The built installer remains at: $installerPath"
        }
        if ($installerProc.ExitCode -eq 3010) {
            Write-Host 'Microsoft Visual C++ runtime setup requested a Windows restart (exit code 3010). Restart Windows, then re-run the installer.' -ForegroundColor Yellow
            exit 3010
        }
        if ($installerProc.ExitCode -ne 0) {
            throw "Installer exited with code $($installerProc.ExitCode). The built installer remains at: $installerPath"
        }
        Write-Host 'In-place update completed.' -ForegroundColor Green
    }
} catch {
    Write-Error $_ -ErrorAction Continue
    if (-not $KeepStaging) {
        Write-Host 'Tip: Re-run with -KeepStaging if you want to inspect the temporary staging directory.' -ForegroundColor Yellow
    }
    exit 1
} finally {
    if ($stageDir -and (Test-Path -LiteralPath $stageDir)) {
        if ($KeepStaging) {
            Write-Host "Staging directory kept at: $stageDir"
        } else {
            Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}
