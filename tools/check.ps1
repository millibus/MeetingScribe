$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    python -B tools/check_repository.py
    if ($LASTEXITCODE -ne 0) {
        throw 'Tracked file validation failed.'
    }

    python -B -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) {
        throw 'Synthetic tests failed.'
    }
}
finally {
    Pop-Location
}
