"""Pure-Python verification tests for Windows installed-app update packaging scripts."""
import ast
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / 'packaging' / 'Build-Update.ps1'
WRAPPER_CMD = ROOT / 'packaging' / 'Update-Installed.cmd'
INSTALLER_NSI = ROOT / 'packaging' / 'installer.nsi'
PREPARE_PAYLOAD = ROOT / 'packaging' / 'prepare_payload.py'
UPDATE_DOC = ROOT / 'docs' / 'WINDOWS-UPDATE.md'


def _executable_ps_lines(text: str) -> list[str]:
    """Return non-comment, non-blank PowerShell lines for command-safety checks."""
    lines = []
    in_block_comment = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith('<#'):
            in_block_comment = True
        if in_block_comment:
            if '#>' in stripped:
                in_block_comment = False
            continue
        if stripped.startswith('#'):
            continue
        lines.append(stripped)
    return lines


def _extract_required_model_files_from_prepare_payload() -> set[str]:
    """Parse packaging/prepare_payload.py to get the exact copied model filenames."""
    tree = ast.parse(PREPARE_PAYLOAD.read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.For) and isinstance(node.iter, ast.List):
            values = [
                elt.value for elt in node.iter.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            ]
            if 'ready.json' in values and 'whisper/model.bin' in values:
                return set(values)
    raise AssertionError('Could not locate required model file list in packaging/prepare_payload.py')


class PackagingUpdateScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ps_bytes = BUILD_SCRIPT.read_bytes()
        cls.ps_text = cls.ps_bytes.decode('ascii')
        cls.cmd_bytes = WRAPPER_CMD.read_bytes()
        cls.cmd_text = cls.cmd_bytes.decode('ascii')
        cls.nsi_text = INSTALLER_NSI.read_text(encoding='utf-8')
        cls.doc_text = UPDATE_DOC.read_text(encoding='utf-8')

    def test_wrapper_cmd_matches_setup_style_and_invokes_build_script(self):
        self.assertIn(b'\r\n', self.cmd_bytes)
        self.assertNotIn(b'\n', self.cmd_bytes.replace(b'\r\n', b''))
        self.assertIn('@echo off', self.cmd_text)
        self.assertIn('cd /d "%~dp0.."', self.cmd_text)
        self.assertIn(
            'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Build-Update.ps1" -Pull',
            self.cmd_text,
        )
        self.assertIn(
            'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Build-Update.ps1" %*',
            self.cmd_text,
        )
        self.assertIn('if errorlevel 1', self.cmd_text)
        self.assertIn('pause', self.cmd_text)

    def test_build_script_is_ascii_crlf_with_strict_mode_and_error_handling(self):
        self.assertTrue(self.ps_text.isascii())
        self.assertIn(b'\r\n', self.ps_bytes)
        self.assertNotIn(b'\n', self.ps_bytes.replace(b'\r\n', b''))
        self.assertIn('Set-StrictMode -Version Latest', self.ps_text)
        self.assertIn("$ErrorActionPreference = 'Stop'", self.ps_text)
        self.assertGreaterEqual(self.ps_text.count('$LASTEXITCODE'), 10)
        for param_name in (
            '[switch]$Pull',
            '[switch]$BuildOnly',
            '[switch]$KeepStaging',
            "[string]$Branch = 'main'",
            '[string]$ModelsDir',
            '[string]$StageRoot',
            '[string]$OutputDir',
            '[string]$PythonPath',
            '[string]$PreviousPayload',
            '[string]$MakeNsisPath',
        ):
            self.assertIn(param_name, self.ps_text)

    def test_refuses_running_meetingscribe_and_never_force_closes(self):
        self.assertIn("Get-Process -Name 'MeetingScribe'", self.ps_text)
        self.assertGreaterEqual(self.ps_text.count('Assert-MeetingScribeNotRunning'), 3)
        for forbidden in ('Stop-Process', 'taskkill', '.Kill(', 'TerminateProcess'):
            self.assertNotIn(forbidden.lower(), self.ps_text.lower())
            self.assertNotIn(forbidden.lower(), self.cmd_text.lower())

    def test_staging_and_output_must_be_outside_repo_and_use_git_ls_files(self):
        self.assertIn('GetUnresolvedProviderPathFromPSPath', self.ps_text)
        self.assertIn('Test-PathInsideDirectory', self.ps_text)
        self.assertIn("Assert-OutsideRepo -Path $stageBase -RepoRoot $repoRoot -Label 'StageRoot'", self.ps_text)
        self.assertIn("Assert-OutsideRepo -Path $resolvedOutputDir -RepoRoot $repoRoot -Label 'OutputDir'", self.ps_text)
        self.assertIn("Assert-OutsideRepo -Path $stageDir -RepoRoot $repoRoot -Label 'Staging directory'", self.ps_text)
        self.assertIn('[System.IO.Path]::GetTempPath()', self.ps_text)
        self.assertIn("Join-Path $localAppData 'MeetingScribe\\Builds'", self.ps_text)
        self.assertIn('ls-files', self.ps_text)
        self.assertIn('if ($KeepStaging)', self.ps_text)
        self.assertIn('} finally {', self.ps_text)

    def test_safe_pull_checks_clean_tree_and_avoids_destructive_git_commands(self):
        self.assertRegex(
            self.ps_text,
            r'try\s*\{\s*\$insideWorkTree\s*=\s*\(& git -C \$repoRoot rev-parse --is-inside-work-tree 2>\$null\)\s*\}\s*catch',
        )
        self.assertIn('status --porcelain', self.ps_text)
        self.assertIn('fetch origin', self.ps_text)
        self.assertIn('pull --ff-only origin $Branch', self.ps_text)
        for line in _executable_ps_lines(self.ps_text):
            if line.startswith('throw '):
                continue
            lower = line.lower()
            self.assertNotIn('git reset', lower, f'Destructive git command on line: {line}')
            self.assertNotIn('git clean', lower, f'Destructive git command on line: {line}')
            self.assertNotIn('git push', lower, f'Unexpected git push on line: {line}')
            self.assertNotIn('git checkout', lower, f'Unexpected git checkout on line: {line}')

    def test_model_discovery_matches_installer_nsi_and_prepare_payload(self):
        install_dir_match = re.search(r'^InstallDir\s+"([^"]+)"', self.nsi_text, re.M)
        self.assertIsNotNone(install_dir_match)
        self.assertEqual(install_dir_match.group(1), r'$LOCALAPPDATA\Programs\MeetingScribe')

        reg_match = re.search(r'^InstallDirRegKey\s+HKCU\s+"([^"]+)"\s+"([^"]+)"', self.nsi_text, re.M)
        self.assertIsNotNone(reg_match)
        reg_subkey, reg_value = reg_match.group(1), reg_match.group(2)

        self.assertIn(f"HKCU:\\{reg_subkey}", self.ps_text)
        self.assertIn(f"-Name '{reg_value}'", self.ps_text)
        self.assertIn("Join-Path $localAppData 'Programs\\MeetingScribe'", self.ps_text)
        self.assertIn("Join-Path $RepoRoot 'models'", self.ps_text)

        expected_models = _extract_required_model_files_from_prepare_payload()
        array_match = re.search(r'\$RequiredModelFiles\s*=\s*@\((.*?)\)', self.ps_text, re.S)
        self.assertIsNotNone(array_match)
        ps_models = {
            item.replace('\\', '/')
            for item in re.findall(r"'([^']+)'", array_match.group(1))
        }
        self.assertEqual(ps_models, expected_models)

    def test_invokes_staged_pyinstaller_prepare_payload_nsis_and_hashes(self):
        self.assertIn("Join-Path $stageSource 'packaging\\MeetingScribe.spec'", self.ps_text)
        self.assertIn('-m PyInstaller --noconfirm --clean --distpath $stageDist --workpath $stageWork $stagedSpec', self.ps_text)
        self.assertIn("Join-Path $stageSource 'packaging\\prepare_payload.py'", self.ps_text)
        self.assertIn("Join-Path $stageSource 'packaging\\installer.nsi'", self.ps_text)
        self.assertIn('"/DPAYLOAD=$payloadDir" "/DOUTPUT=$installerPath" $stagedNsi', self.ps_text)
        self.assertIn('Get-FileHash -LiteralPath $installerPath -Algorithm SHA256', self.ps_text)
        self.assertIn('Get-FileHash -LiteralPath $exePath -Algorithm SHA256', self.ps_text)
        self.assertIn("Join-Path $pf86 'NSIS\\makensis.exe'", self.ps_text)
        self.assertIn("Join-Path $pf 'NSIS\\makensis.exe'", self.ps_text)
        self.assertIn('Start-Process -FilePath $installerPath -PassThru -Wait', self.ps_text)
        self.assertNotIn("'/S'", self.ps_text)
        self.assertNotIn('"/S"', self.ps_text)
        for forbidden in ('Invoke-WebRequest', 'Invoke-RestMethod', 'signtool', 'New-SelfSignedCertificate', 'gh release'):
            self.assertNotIn(forbidden.lower(), self.ps_text.lower())

    def test_windows_update_doc_covers_both_options_accurately(self):
        for required_phrase in (
            'Setup.cmd',
            'Update.cmd',
            'Update.ps1',
            'Start MeetingScribe.cmd',
            'packaging\\Update-Installed.cmd',
            'packaging\\Build-Update.ps1',
            '-Pull',
            '-BuildOnly',
            '-KeepStaging',
            'Python 3.12',
            'pyinstaller',
            'pefile',
            'NSIS',
            r'%LOCALAPPDATA%\MeetingScribe',
            r'%LOCALAPPDATA%\Programs\MeetingScribe',
            'unsigned',
        ):
            self.assertIn(required_phrase, self.doc_text)

    def test_no_prohibited_generated_artifacts_exist_in_repo(self):
        for generated in (
            ROOT / 'packaging' / 'version.nsh',
            ROOT / 'packaging' / 'uninstall-files.nsh',
            ROOT / 'packaging' / 'obsolete-files.nsh',
            ROOT / 'build',
            ROOT / 'dist',
        ):
            self.assertFalse(generated.exists(), f'Unexpected generated build artifact in repo: {generated}')

        checker = subprocess.run(
            [sys.executable, str(ROOT / 'tools' / 'check_repository.py')],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(checker.returncode, 0, checker.stdout + checker.stderr)

    @unittest.skipUnless(shutil.which('powershell.exe') or shutil.which('pwsh'), 'PowerShell is unavailable')
    def test_powershell_parser_accepts_build_update_script(self):
        shell = shutil.which('powershell.exe') or shutil.which('pwsh')
        parse_cmd = (
            "$errors = $null; "
            f"[void][System.Management.Automation.Language.Parser]::ParseFile('{BUILD_SCRIPT}', [ref]$null, [ref]$errors); "
            "if ($errors -and $errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_.Message }; exit 1 }"
        )
        result = subprocess.run([shell, '-NoProfile', '-Command', parse_cmd], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
