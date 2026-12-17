param([string]$PythonPath)
$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'tools\resolve_setup_python.ps1')

$actual = Test-SetupPythonCommand -Command $PythonPath
if (-not $actual) { throw 'The test interpreter must be compatible 64-bit Python.' }

$script:commands = @{}
$script:responses = @{}
$script:attempts = @()
function Get-Command {
    param($Name, $CommandType, $ErrorAction)
    if ($script:commands.ContainsKey($Name)) {
        return [PSCustomObject]@{ Source = $script:commands[$Name] }
    }
    return $null
}
function Test-SetupPythonCommand {
    param([string]$Command, [string[]]$Arguments = @())
    $key = "$Command $($Arguments -join ' ')".Trim()
    $script:attempts += $key
    return $script:responses[$key]
}
function Assert-Resolution {
    param($Expected, $ExpectedAttempts, [string]$Explicit = '')
    $script:attempts = @()
    $result = Resolve-SetupPython -PythonPath $Explicit
    if ($result -ne $Expected -or ($script:attempts -join '|') -ne $ExpectedAttempts) {
        throw "Resolution mismatch: $result; attempts: $($script:attempts -join '|')"
    }
}
function Assert-Rejected {
    param([string]$Explicit = '')
    $threw = $false
    try { Resolve-SetupPython -PythonPath $Explicit | Out-Null } catch { $threw = $true }
    if (-not $threw) { throw 'An unusable interpreter must stop setup.' }
}

$script:commands = @{ py = 'launcher'; python = 'path-python' }
$script:responses = @{ 'launcher -3.12' = 'C:\Python312\python.exe'; 'path-python' = 'C:\Python313\python.exe' }
Assert-Resolution 'C:\Python312\python.exe' 'launcher -3.12'

$script:responses = @{ 'path-python' = 'C:\Python313\python.exe' }
Assert-Resolution 'C:\Python313\python.exe' 'launcher -3.12|path-python'

# Other supported launcher versions are considered when PATH is incompatible.
$script:responses = @{ 'launcher -3.13' = 'C:\Python313\python.exe' }
Assert-Resolution 'C:\Python313\python.exe' 'launcher -3.12|path-python|launcher -3.13'

# Unsupported older launcher versions (3.10/3.11) must not be selected.
$script:responses = @{ 'launcher -3.11' = 'C:\Python311\python.exe'; 'launcher -3.10' = 'C:\Python310\python.exe' }
Assert-Rejected

$script:commands = @{ python = 'path-python' }
$script:responses = @{ 'path-python' = 'C:\Python312\python.exe' }
Assert-Resolution 'C:\Python312\python.exe' 'path-python'

$script:responses = @{}
$script:responses[$PSCommandPath] = 'C:\Custom Python\python.exe'
Assert-Resolution 'C:\Custom Python\python.exe' $PSCommandPath $PSCommandPath
$script:responses = @{}
Assert-Rejected $PSCommandPath

$script:commands = @{}
Assert-Rejected
Write-Host '8 resolver scenarios passed.'
