import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import core
from tools import check_repository, check_setup_python

REPO_ROOT = Path(__file__).resolve().parents[1]


class SetupInterpreterTests(unittest.TestCase):
    def test_supported_versions_return_exact_executable_with_spaces(self):
        for minor in (12, 13):
            with self.subTest(minor=minor), \
                    patch.object(check_setup_python.sys, 'version_info', (3, minor, 0)), \
                    patch.object(check_setup_python.sys, 'executable', 'C:\\Python Folder\\python.exe'), \
                    patch.object(check_setup_python.struct, 'calcsize', return_value=8):
                self.assertEqual(check_setup_python.validated_executable(), 'C:\\Python Folder\\python.exe')

    def test_unsupported_versions_stop_before_setup(self):
        for version in [(2, 7), (3, 9), (3, 10), (3, 11), (3, 14), (4, 0)]:
            with self.subTest(version=version), patch.object(check_setup_python.sys, 'version_info', version):
                with self.assertRaisesRegex(ValueError, 'Python 3.12'):
                    check_setup_python.validated_executable()

    def test_32_bit_python_is_rejected_even_for_supported_version(self):
        with patch.object(check_setup_python.sys, 'version_info', (3, 12, 0)), \
                patch.object(check_setup_python.struct, 'calcsize', return_value=4):
            with self.assertRaisesRegex(ValueError, '64-bit Python'):
                check_setup_python.validated_executable()

    def test_success_cli_preserves_unicode_paths_in_ascii_json(self):
        output = io.StringIO()
        executable = 'C:\\Zoë Python Folder\\python.exe'
        with patch.object(check_setup_python, 'validated_executable', return_value=executable), \
                contextlib.redirect_stdout(output):
            self.assertEqual(check_setup_python.main(), 0)
        self.assertEqual(json.loads(output.getvalue()), executable)
        self.assertTrue(output.getvalue().isascii())

    def test_failure_cli_reports_no_interpreter_on_stdout(self):
        output, error = io.StringIO(), io.StringIO()
        with patch.object(check_setup_python, 'validated_executable', side_effect=ValueError('Unsupported interpreter')), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            self.assertEqual(check_setup_python.main(), 1)
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(error.getvalue(), 'Unsupported interpreter\n')

    def test_probe_runs_without_application_dependencies(self):
        probe = REPO_ROOT / 'tools' / 'check_setup_python.py'
        result = subprocess.run([sys.executable, '-I', '-B', str(probe)], capture_output=True, text=True)
        try:
            expected = check_setup_python.validated_executable()
        except ValueError:
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, '')
            self.assertTrue(result.stderr.strip())
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), expected)

    @unittest.skipUnless(shutil.which('powershell.exe') or shutil.which('pwsh'), 'PowerShell is unavailable')
    def test_powershell_launcher_path_fallback_and_explicit_path(self):
        shell = shutil.which('powershell.exe') or shutil.which('pwsh')
        script = Path(__file__).with_name('test_setup_resolver.ps1')
        result = subprocess.run(
            [shell, '-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', str(script),
             '-PythonPath', sys.executable],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('8 resolver scenarios passed', result.stdout)

    def test_setup_scripts_enforce_python_312_forward_args_and_keep_repo_clean(self):
        resolver = (REPO_ROOT / 'tools' / 'resolve_setup_python.ps1').read_text(encoding='utf-8')
        self.assertIn("'-3.12'", resolver)
        self.assertIn("'-3.13'", resolver)
        self.assertNotIn("'-3.11'", resolver)
        self.assertNotIn("'-3.10'", resolver)
        self.assertIn('3.12-3.13', resolver)

        setup_cmd = (REPO_ROOT / 'Setup.cmd').read_text(encoding='utf-8')
        self.assertRegex(setup_cmd, r'Setup\.ps1"\s+%\*')

        setup_ps1 = (REPO_ROOT / 'Setup.ps1').read_text(encoding='utf-8')
        self.assertIn('3.12-3.13', setup_ps1)
        self.assertIn(r"'.venv\installed-versions.txt'", setup_ps1)
        self.assertNotIn("Join-Path $PSScriptRoot 'installed-versions.txt'", setup_ps1)

    def test_start_launcher_uses_find_spec_checks_scipy_and_surfaces_diagnostics(self):
        launcher = (REPO_ROOT / 'Start MeetingScribe.cmd').read_text(encoding='utf-8')
        self.assertNotIn('>nul', launcher.lower())
        self.assertNotIn('2>&1', launcher)
        match = re.search(r'-c\s+"([^"]+)"', launcher)
        self.assertIsNotNone(match, 'Expected Python preflight -c probe in Start MeetingScribe.cmd')
        probe_code = match.group(1)
        self.assertIn('importlib.util.find_spec', probe_code)
        for pkg in ('pyaudiowpatch', 'faster_whisper', 'scipy', 'sherpa_onnx', 'docx'):
            self.assertIn(f"'{pkg}'", probe_code)
        self.assertNotIn('import faster_whisper', probe_code)

        # Missing scipy should exit cleanly with diagnostic naming scipy.
        with patch.object(importlib.util, 'find_spec', side_effect=lambda name: None if name == 'scipy' else object()), \
             patch.object(core, 'models_ready', return_value=True):
            with self.assertRaises(SystemExit) as ctx:
                exec(compile(probe_code, 'Start MeetingScribe.cmd', 'exec'), {})
            self.assertIn('scipy', str(ctx.exception))

        # Missing models should exit cleanly with diagnostic naming models.
        with patch.object(importlib.util, 'find_spec', return_value=object()), \
             patch.object(core, 'models_ready', return_value=False):
            with self.assertRaises(SystemExit) as ctx:
                exec(compile(probe_code, 'Start MeetingScribe.cmd', 'exec'), {})
            self.assertIn('models', str(ctx.exception).lower())

        # All specs present and models ready should pass without raising or importing av.
        with patch.object(importlib.util, 'find_spec', return_value=object()), \
             patch.object(core, 'models_ready', return_value=True):
            exec(compile(probe_code, 'Start MeetingScribe.cmd', 'exec'), {})
        self.assertNotIn('av', sys.modules)

    def test_repository_checker_and_gitignore_block_private_exports_logs_and_work(self):
        blocked = [
            'Weekly Sync TRANSCRIPT.txt',
            'nested/Review transcript.txt',
            'transcript.txt',
            'app-error.log',
            '.live/worker.log',
            'speakers.json',
            '.live/speakers.json',
            'preview.json',
            'packaging/obsolete-files.nsh',
            'obsolete-files.nsh',
            'MeetingScribe-bundle.zip',
            'work/scratch.txt',
            'Work/packaging/report.json',
        ]
        for path in blocked:
            with self.subTest(blocked=path):
                self.assertTrue(check_repository.is_blocked_path(path))

        allowed = [
            'README.md',
            'core.py',
            'transcript_view.py',
            'docs/ROADMAP.md',
            'installed-versions.txt',
            '.env.example',
        ]
        for path in allowed:
            with self.subTest(allowed=path):
                self.assertFalse(check_repository.is_blocked_path(path))

        gitignore = (REPO_ROOT / '.gitignore').read_text(encoding='utf-8')
        for entry in ('* TRANSCRIPT.txt', 'speakers.json', 'preview.json', 'obsolete-files.nsh', '*.log', '*.zip', 'work/'):
            self.assertIn(entry, gitignore)


if __name__ == '__main__':
    unittest.main()
