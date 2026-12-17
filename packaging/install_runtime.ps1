$ErrorActionPreference = 'Stop'
$runtimeDownload = Join-Path ([IO.Path]::GetTempPath()) ('MeetingScribe-runtime-' + [guid]::NewGuid() + '.exe')
try {
    $registry64 = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry64)
    try {
        $runtimeKey = $registry64.OpenSubKey('SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64')
        if ($null -ne $runtimeKey) {
            try {
                $runtimeVersion = [version]([string]$runtimeKey.GetValue('Version')).TrimStart('v')
                if ($runtimeKey.GetValue('Installed') -eq 1 -and $runtimeVersion -ge [version]'14.44') { exit 0 }
            } finally { $runtimeKey.Dispose() }
        }
    } finally { $registry64.Dispose() }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -UseBasicParsing -Uri 'https://aka.ms/vc14/vc_redist.x64.exe' -OutFile $runtimeDownload
    $runtimeSignature = Get-AuthenticodeSignature -LiteralPath $runtimeDownload
    if ($runtimeSignature.Status -ne 'Valid' -or $runtimeSignature.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation(,|$)') {
        throw 'Microsoft runtime signature verification failed.'
    }
    $runtimeProcess = Start-Process -FilePath $runtimeDownload -ArgumentList '/install', '/norestart' -PassThru -Wait -WindowStyle Normal
    if ($runtimeProcess.ExitCode -notin 0, 1638, 3010) { throw ('Microsoft runtime installation failed: ' + $runtimeProcess.ExitCode) }
    if ($runtimeProcess.ExitCode -eq 3010) { exit 3010 }
    exit 0
} catch {
    Write-Error $_
    exit 1
} finally {
    if (Test-Path -LiteralPath $runtimeDownload) { Remove-Item -LiteralPath $runtimeDownload -Force }
}
