$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent
. (Join-Path $repoRoot 'Update.ps1')

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw "Assertion failed: $Message" }
}

$sampleRoot = 'C:\Users\Jane Doe\MeetingScribe'

Assert-True (Test-MeetingScribeProcess -Name 'MeetingScribe.exe' -CommandLine '"C:\Program Files\MeetingScribe\MeetingScribe.exe"' -RepoRoot $sampleRoot) 'MeetingScribe.exe must be detected'

Assert-True (Test-MeetingScribeProcess -Name 'pythonw.exe' -CommandLine '"C:\Users\Jane Doe\MeetingScribe\.venv\Scripts\pythonw.exe" "C:\Users\Jane Doe\MeetingScribe\app.py"' -RepoRoot $sampleRoot) 'pythonw.exe running app.py with spaces must be detected'

Assert-True (Test-MeetingScribeProcess -Name 'python.exe' -CommandLine 'python.exe -B -u .\app.py' -RepoRoot $sampleRoot) 'python.exe running relative app.py must be detected'

Assert-True (-not (Test-MeetingScribeProcess -Name 'python.exe' -CommandLine 'python.exe "C:\Work\webapp.py"' -RepoRoot $sampleRoot)) 'webapp.py must not match'

Assert-True (-not (Test-MeetingScribeProcess -Name 'python.exe' -CommandLine 'python.exe -c "print(''app.py'')"' -RepoRoot $sampleRoot)) 'python -c must not match'

Assert-True (-not (Test-MeetingScribeProcess -Name 'python.exe' -CommandLine 'python.exe "C:\OtherProject\app.py"' -RepoRoot $sampleRoot)) 'unrelated project app.py must not match'

$mockProcs = @(
    [PSCustomObject]@{ ProcessId = 100; Name = 'python.exe'; CommandLine = 'python.exe app.py' },
    [PSCustomObject]@{ ProcessId = 200; Name = 'MeetingScribe.exe'; CommandLine = 'MeetingScribe.exe' },
    [PSCustomObject]@{ ProcessId = 300; Name = 'notepad.exe'; CommandLine = 'notepad.exe app.py' }
)
$found = @(Find-RunningMeetingScribe -Processes $mockProcs -RepoRoot $sampleRoot -IgnoreProcessIds @(100))
Assert-True ($found.Count -eq 1 -and $found[0].ProcessId -eq 200) 'IgnoreProcessIds must exclude ignored PID and keep MeetingScribe.exe'

$script:cimProcs = @(
    [PSCustomObject]@{ ProcessId = 4321; Name = 'pythonw.exe'; CommandLine = '"C:\Users\Jane Doe\MeetingScribe\.venv\Scripts\pythonw.exe" "C:\Users\Jane Doe\MeetingScribe\app.py"' }
)
function Get-CimInstance {
    param($ClassName, $ErrorAction)
    return $script:cimProcs
}
$refused = $false
try {
    Assert-MeetingScribeNotRunning -RepoRoot $sampleRoot
} catch {
    $refused = $_.Exception.Message -like '*Close MeetingScribe*'
}
Assert-True $refused 'Assert-MeetingScribeNotRunning must refuse with guidance to close MeetingScribe'

$script:cimProcs = @(
    [PSCustomObject]@{ ProcessId = 9999; Name = 'python.exe'; CommandLine = 'python.exe tools\update_source.py' }
)
Assert-MeetingScribeNotRunning -RepoRoot $sampleRoot

Write-Host '8 updater script scenarios passed.'
