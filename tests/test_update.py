import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import update_source

ROOT = Path(__file__).resolve().parents[1]


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ['git', *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
        encoding='utf-8',
    )


def _init_repo_pair(base: Path, branch: str = 'main') -> tuple[Path, Path, Path]:
    """Create a bare origin remote, a local checkout, and a peer clone for pushing."""
    origin = base / 'origin.git'
    local = base / 'MeetingScribe checkout'
    peer = base / 'peer'

    _run_git(base, 'init', '--bare', '--initial-branch', branch, str(origin))
    _run_git(base, 'clone', str(origin), str(local))
    for repo in (local,):
        _run_git(repo, 'config', 'user.name', 'Test User')
        _run_git(repo, 'config', 'user.email', 'test@example.invalid')
        _run_git(repo, 'config', 'commit.gpgsign', 'false')

    (local / '.gitignore').write_text(
        'Meetings/\nmodels/\nsettings.json\n.venv/\n',
        encoding='utf-8',
    )
    (local / 'app.py').write_text('VERSION = 1\n', encoding='utf-8')
    (local / 'requirements.txt').write_text('faster-whisper==1.2.1\n', encoding='utf-8')
    _run_git(local, 'add', '.gitignore', 'app.py', 'requirements.txt')
    _run_git(local, 'commit', '-m', 'Initial commit')
    _run_git(local, 'push', '-u', 'origin', branch)

    _run_git(base, 'clone', str(origin), str(peer))
    _run_git(peer, 'config', 'user.name', 'Peer User')
    _run_git(peer, 'config', 'user.email', 'peer@example.invalid')
    _run_git(peer, 'config', 'commit.gpgsign', 'false')
    return origin, local, peer


class RunningProcessDetectionTests(unittest.TestCase):
    def test_split_windows_cmdline_preserves_spaces_and_backslashes(self):
        cmd = r'"C:\Users\Jane Doe\Meeting Scribe\.venv\Scripts\pythonw.exe" "C:\Users\Jane Doe\Meeting Scribe\app.py"'
        self.assertEqual(
            update_source.split_windows_cmdline(cmd),
            [
                r'C:\Users\Jane Doe\Meeting Scribe\.venv\Scripts\pythonw.exe',
                r'C:\Users\Jane Doe\Meeting Scribe\app.py',
            ],
        )

    def test_detects_packaged_meetingscribe_exe_case_insensitively(self):
        self.assertTrue(update_source.is_meetingscribe_process('MeetingScribe.exe', ''))
        self.assertTrue(update_source.is_meetingscribe_process('MEETINGSCRIBE.EXE', 'MeetingScribe.exe'))
        self.assertTrue(update_source.is_meetingscribe_process('MeetingScribe', None))

    def test_detects_python_and_pythonw_running_app_py(self):
        repo = Path(r'C:\Users\Jane Doe\My Checkout')
        cases = [
            ('pythonw.exe', r'"C:\Users\Jane Doe\My Checkout\.venv\Scripts\pythonw.exe" "C:\Users\Jane Doe\My Checkout\app.py"'),
            ('python.exe', r'python.exe -B -u .\app.py'),
            ('python.exe', 'python.exe app.py'),
            ('py.exe', r'py.exe -3.12 "C:\Users\Jane Doe\MeetingScribe\app.py"'),
            ('python3.12.exe', 'python3.12.exe -W ignore app.py'),
        ]
        for name, cmd in cases:
            with self.subTest(name=name, cmd=cmd):
                self.assertTrue(update_source.is_meetingscribe_process(name, cmd, repo_root=repo))

    def test_ignores_unrelated_processes_and_inline_scripts(self):
        repo = Path(r'C:\Users\Jane Doe\MeetingScribe')
        cases = [
            ('notepad.exe', r'notepad.exe "C:\Users\Jane Doe\MeetingScribe\app.py"'),
            ('python.exe', r'python.exe "C:\Users\Jane Doe\MeetingScribe\webapp.py"'),
            ('python.exe', r'python.exe tests\test_app.py'),
            ('python.exe', 'python.exe -c "print(\'app.py\')"'),
            ('python.exe', 'python.exe -m unittest tests.test_update'),
            ('python.exe', r'python.exe tools\update_source.py git-update --repo .'),
            ('python.exe', None),
            ('python.exe', r'python.exe "C:\OtherProject\app.py"'),
        ]
        for name, cmd in cases:
            with self.subTest(name=name, cmd=cmd):
                self.assertFalse(update_source.is_meetingscribe_process(name, cmd, repo_root=repo))

    def test_ensure_no_running_meetingscribe_refuses_with_guidance_and_respects_ignore_pids(self):
        procs = [
            {'ProcessId': 111, 'Name': 'python.exe', 'CommandLine': 'python.exe app.py'},
            {'ProcessId': 222, 'Name': 'MeetingScribe.exe', 'CommandLine': 'MeetingScribe.exe'},
        ]
        with self.assertRaisesRegex(update_source.UpdateRefusedError, 'Close MeetingScribe'):
            update_source.ensure_no_running_meetingscribe(procs)

        update_source.ensure_no_running_meetingscribe(procs, ignore_pids=[111, 222])

    def test_cli_check_running_exit_codes(self):
        payload = json.dumps([
            {'ProcessId': 4242, 'Name': 'pythonw.exe', 'CommandLine': r'pythonw.exe "C:\MeetingScribe\app.py"'},
        ])
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, 'stdin', io.StringIO(payload)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = update_source.main(['check-running', '--repo', r'C:\MeetingScribe'])
        self.assertEqual(code, 1)
        self.assertIn('Close MeetingScribe', err.getvalue())

        clear_payload = json.dumps([
            {'ProcessId': 4243, 'Name': 'python.exe', 'CommandLine': r'python.exe tools\update_source.py'},
        ])
        out2, err2 = io.StringIO(), io.StringIO()
        with patch.object(sys, 'stdin', io.StringIO(clear_payload)), \
                contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
            code2 = update_source.main(['check-running', '--repo', r'C:\MeetingScribe'])
        self.assertEqual(code2, 0)
        self.assertEqual(err2.getvalue(), '')


class GitUpdateTests(unittest.TestCase):
    def test_clean_fast_forward_update_advances_head_and_preserves_user_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, local, peer = _init_repo_pair(Path(tmp))

            meeting_wav = local / 'Meetings' / '2026-01-01' / 'mic.wav'
            meeting_wav.parent.mkdir(parents=True)
            meeting_wav.write_bytes(b'RIFF-synthetic-audio-bytes')
            model_ready = local / 'models' / 'ready.json'
            model_ready.parent.mkdir(parents=True)
            model_ready.write_text('{"asr": "local"}\n', encoding='utf-8')
            settings_file = local / 'settings.json'
            settings_file.write_text('{"speaker": "You"}\n', encoding='utf-8')
            venv_stamp = local / '.venv' / update_source.REQUIREMENTS_STAMP_NAME
            venv_stamp.parent.mkdir(parents=True)
            venv_stamp.write_text('deadbeef\n', encoding='utf-8')

            (peer / 'app.py').write_text('VERSION = 2\n', encoding='utf-8')
            _run_git(peer, 'add', 'app.py')
            _run_git(peer, 'commit', '-m', 'Bump version to 2')
            _run_git(peer, 'push', 'origin', 'main')

            result = update_source.git_update(local)
            self.assertTrue(result['updated'])
            self.assertNotEqual(result['before'], result['after'])
            self.assertEqual((local / 'app.py').read_text(encoding='utf-8'), 'VERSION = 2\n')

            self.assertEqual(meeting_wav.read_bytes(), b'RIFF-synthetic-audio-bytes')
            self.assertEqual(model_ready.read_text(encoding='utf-8'), '{"asr": "local"}\n')
            self.assertEqual(settings_file.read_text(encoding='utf-8'), '{"speaker": "You"}\n')
            self.assertEqual(venv_stamp.read_text(encoding='utf-8'), 'deadbeef\n')

            again = update_source.git_update(local)
            self.assertFalse(again['updated'])
            self.assertEqual(again['before'], again['after'])

    def test_dirty_tracked_file_is_refused_and_edit_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, local, peer = _init_repo_pair(Path(tmp))
            (peer / 'app.py').write_text('VERSION = 2\n', encoding='utf-8')
            _run_git(peer, 'add', 'app.py')
            _run_git(peer, 'commit', '-m', 'Upstream change')
            _run_git(peer, 'push', 'origin', 'main')

            before_head = _run_git(local, 'rev-parse', 'HEAD').stdout.strip()
            (local / 'app.py').write_text('VERSION = 999  # local edit\n', encoding='utf-8')

            with self.assertRaisesRegex(update_source.UpdateRefusedError, 'uncommitted changes'):
                update_source.git_update(local)

            self.assertEqual((local / 'app.py').read_text(encoding='utf-8'), 'VERSION = 999  # local edit\n')
            self.assertEqual(_run_git(local, 'rev-parse', 'HEAD').stdout.strip(), before_head)

    def test_dirty_staged_and_untracked_files_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, local, _ = _init_repo_pair(Path(tmp))

            untracked = local / 'scratch_notes.txt'
            untracked.write_text('keep me\n', encoding='utf-8')
            with self.assertRaisesRegex(update_source.UpdateRefusedError, 'uncommitted changes'):
                update_source.git_update(local)
            self.assertEqual(untracked.read_text(encoding='utf-8'), 'keep me\n')

            _run_git(local, 'add', 'scratch_notes.txt')
            with self.assertRaisesRegex(update_source.UpdateRefusedError, 'uncommitted changes'):
                update_source.git_update(local)
            self.assertEqual(untracked.read_text(encoding='utf-8'), 'keep me\n')

    def test_non_fast_forward_diverged_history_is_refused_and_local_commit_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, local, peer = _init_repo_pair(Path(tmp))

            (peer / 'upstream.txt').write_text('from upstream\n', encoding='utf-8')
            _run_git(peer, 'add', 'upstream.txt')
            _run_git(peer, 'commit', '-m', 'Upstream commit')
            _run_git(peer, 'push', 'origin', 'main')

            (local / 'local_only.txt').write_text('keep local commit\n', encoding='utf-8')
            _run_git(local, 'add', 'local_only.txt')
            _run_git(local, 'commit', '-m', 'Local divergent commit')
            local_head = _run_git(local, 'rev-parse', 'HEAD').stdout.strip()

            with self.assertRaisesRegex(update_source.UpdateRefusedError, 'Fast-forward pull'):
                update_source.git_update(local)

            self.assertEqual(_run_git(local, 'rev-parse', 'HEAD').stdout.strip(), local_head)
            self.assertEqual((local / 'local_only.txt').read_text(encoding='utf-8'), 'keep local commit\n')
            self.assertFalse((local / 'upstream.txt').exists())

    def test_wrong_branch_refused_and_explicit_branch_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, local, peer = _init_repo_pair(Path(tmp))

            _run_git(local, 'checkout', '-b', 'feature/test-branch')
            _run_git(local, 'push', '-u', 'origin', 'feature/test-branch')

            with self.assertRaisesRegex(update_source.UpdateRefusedError, "expected 'main'"):
                update_source.git_update(local)

            _run_git(peer, 'fetch', 'origin')
            _run_git(peer, 'checkout', '-b', 'feature/test-branch', 'origin/feature/test-branch')
            (peer / 'feature.txt').write_text('hello\n', encoding='utf-8')
            _run_git(peer, 'add', 'feature.txt')
            _run_git(peer, 'commit', '-m', 'Feature update')
            _run_git(peer, 'push', 'origin', 'feature/test-branch')

            result = update_source.git_update(local, branch='feature/test-branch')
            self.assertTrue(result['updated'])
            self.assertEqual((local / 'feature.txt').read_text(encoding='utf-8'), 'hello\n')

    def test_detached_head_non_git_missing_git_and_bad_args_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            _, local, _ = _init_repo_pair(base)
            head = _run_git(local, 'rev-parse', 'HEAD').stdout.strip()
            _run_git(local, 'checkout', '--detach', head)

            with self.assertRaisesRegex(update_source.UpdateRefusedError, 'detached HEAD'):
                update_source.git_update(local)

            plain_dir = base / 'not-a-repo'
            plain_dir.mkdir()
            with self.assertRaisesRegex(update_source.UpdateRefusedError, 'not a Git repository'):
                update_source.git_update(plain_dir)

            with patch.object(update_source.shutil, 'which', return_value=None):
                with self.assertRaisesRegex(update_source.UpdateRefusedError, 'Git was not found'):
                    update_source.git_update(local)

            for bad in ('', '   ', '--upload-pack=evil', 'main..other', 'bad branch'):
                with self.subTest(bad=bad):
                    with self.assertRaises(update_source.UpdateRefusedError):
                        update_source.git_update(local, branch=bad)

    def test_cli_git_update_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, local, peer = _init_repo_pair(Path(tmp))
            (peer / 'app.py').write_text('VERSION = 3\n', encoding='utf-8')
            _run_git(peer, 'add', 'app.py')
            _run_git(peer, 'commit', '-m', 'Version 3')
            _run_git(peer, 'push', 'origin', 'main')

            script = ROOT / 'tools' / 'update_source.py'
            proc = subprocess.run(
                [sys.executable, '-I', '-B', str(script), 'git-update', '--repo', str(local)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn('Updated main:', proc.stdout)
            self.assertEqual((local / 'app.py').read_text(encoding='utf-8'), 'VERSION = 3\n')


class DependencyHashTests(unittest.TestCase):
    def test_requirements_hash_fast_path_and_reinstall_triggers(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo'
            repo.mkdir()
            req = repo / 'requirements.txt'
            req.write_text('faster-whisper==1.2.1\nscipy==1.18.1\n', encoding='utf-8')
            venv = repo / '.venv'

            missing = update_source.check_dependencies_needed(repo, venv)
            self.assertTrue(missing['needs_install'])
            self.assertEqual(missing['reason'], 'venv_missing')

            venv.mkdir()
            no_stamp = update_source.check_dependencies_needed(repo, venv)
            self.assertTrue(no_stamp['needs_install'])
            self.assertEqual(no_stamp['reason'], 'stamp_missing')

            recorded = update_source.record_requirements_stamp(repo, venv)
            expected_sha = hashlib.sha256(req.read_bytes()).hexdigest()
            self.assertEqual(recorded, expected_sha)
            stamp_file = venv / update_source.REQUIREMENTS_STAMP_NAME
            self.assertTrue(stamp_file.is_file())
            self.assertEqual(stamp_file.read_text(encoding='utf-8').strip(), expected_sha)

            fast = update_source.check_dependencies_needed(repo, venv)
            self.assertFalse(fast['needs_install'])
            self.assertEqual(fast['reason'], 'up_to_date')

            forced = update_source.check_dependencies_needed(repo, venv, force_reinstall=True)
            self.assertTrue(forced['needs_install'])
            self.assertEqual(forced['reason'], 'forced')

            req.write_text('faster-whisper==1.2.1\nscipy==1.18.2\n', encoding='utf-8')
            changed = update_source.check_dependencies_needed(repo, venv)
            self.assertTrue(changed['needs_install'])
            self.assertEqual(changed['reason'], 'requirements_changed')
            self.assertNotEqual(changed['current_hash'], changed['recorded_hash'])

    def test_cli_check_deps_and_record_deps_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo with spaces'
            venv = repo / '.venv'
            venv.mkdir(parents=True)
            req = repo / 'requirements.txt'
            req.write_text('python-docx>=1.1,<2\n', encoding='utf-8')

            script = ROOT / 'tools' / 'update_source.py'
            check1 = subprocess.run(
                [sys.executable, '-I', '-B', str(script), 'check-deps', '--repo', str(repo), '--venv', str(venv)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(check1.returncode, 2, check1.stderr)

            record = subprocess.run(
                [sys.executable, '-I', '-B', str(script), 'record-deps', '--repo', str(repo), '--venv', str(venv)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(record.returncode, 0, record.stderr)

            check2 = subprocess.run(
                [sys.executable, '-I', '-B', str(script), 'check-deps', '--repo', str(repo), '--venv', str(venv)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(check2.returncode, 0, check2.stderr)

            check_forced = subprocess.run(
                [sys.executable, '-I', '-B', str(script), 'check-deps', '--repo', str(repo), '--venv', str(venv), '--force'],
                capture_output=True,
                text=True,
            )
            self.assertEqual(check_forced.returncode, 2, check_forced.stderr)


class UpdateScriptStructureTests(unittest.TestCase):
    def test_cim_fallback_checks_python_and_fails_closed(self):
        text = (ROOT / 'Update.ps1').read_text(encoding='ascii')
        fallback = text.split('function Assert-MeetingScribeNotRunning', 1)[1]
        fallback = fallback.split('function Invoke-MeetingScribeUpdate', 1)[0]
        fallback = fallback.split('Get-CimInstance', 1)[1].split(
            '$running = @(Find-RunningMeetingScribe', 1)[0]
        self.assertIn('Get-Process -ErrorAction Stop', fallback)
        for name in ('MeetingScribe', 'python', 'python3', 'pythonw'):
            self.assertIn(f"'{name}'", fallback)
        self.assertEqual(len(re.findall(r'throw "[^"\n]*Close MeetingScribe', fallback)), 2)

    def test_update_cmd_invokes_update_ps1_with_bypass_and_crlf(self):
        raw = (ROOT / 'Update.cmd').read_bytes()
        self.assertIn(b'\r\n', raw)
        text = raw.decode('ascii')
        self.assertIn('cd /d "%~dp0"', text)
        self.assertIn('powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Update.ps1" %*', text)
        self.assertIn('if errorlevel 1', text)
        self.assertIn('pause', text)

    def test_update_ps1_parameters_safety_and_structure(self):
        raw = (ROOT / 'Update.ps1').read_bytes()
        self.assertIn(b'\r\n', raw)
        text = raw.decode('ascii')

        self.assertIn("$ErrorActionPreference = 'Stop'", text)
        self.assertRegex(text, r"\[string\]\$Branch\s*=\s*'main'")
        self.assertRegex(text, r"\[string\]\$Remote\s*=\s*'origin'")
        self.assertRegex(text, r"\[string\]\$PythonPath\s*=\s*''")
        self.assertIn('[switch]$ForceReinstall', text)
        self.assertIn('[switch]$NoLaunch', text)

        self.assertIn('Assert-MeetingScribeNotRunning', text)
        self.assertIn('Win32_Process', text)
        self.assertIn(r'tools\resolve_setup_python.ps1', text)
        self.assertIn('Resolve-SetupPython', text)
        self.assertIn('Test-SetupPythonCommand', text)
        self.assertIn(r'tools\update_source.py', text)
        self.assertIn('git-update', text)
        self.assertIn('check-deps', text)
        self.assertIn('record-deps', text)
        self.assertIn('pip install -r', text)
        self.assertIn('from core import models_ready', text)
        self.assertIn('setup_models.py', text)
        self.assertIn('Start MeetingScribe.cmd', text)
        self.assertIn('if (-not $NoLaunch)', text)
        self.assertIn('$LASTEXITCODE', text)

    def test_no_destructive_or_cloud_commands_in_updater_files(self):
        forbidden = [
            re.compile(r'git\s+reset\b', re.IGNORECASE),
            re.compile(r'git\s+clean\b', re.IGNORECASE),
            re.compile(r'Stop-Process\b', re.IGNORECASE),
            re.compile(r'taskkill\b', re.IGNORECASE),
            re.compile(r'\.Kill\s*\(', re.IGNORECASE),
            re.compile(r'Remove-Item\b', re.IGNORECASE),
            re.compile(r'installed-versions\.txt', re.IGNORECASE),
            re.compile(r'https?://', re.IGNORECASE),
        ]
        for rel in ('Update.cmd', 'Update.ps1', 'tools/update_source.py'):
            content = (ROOT / rel).read_text(encoding='utf-8')
            for pattern in forbidden:
                with self.subTest(file=rel, pattern=pattern.pattern):
                    self.assertIsNone(pattern.search(content))

    @unittest.skipUnless(shutil.which('powershell.exe') or shutil.which('pwsh'), 'PowerShell is unavailable')
    def test_powershell_updater_script_scenarios(self):
        shell = shutil.which('powershell.exe') or shutil.which('pwsh')
        script = Path(__file__).with_name('test_update_script.ps1')
        result = subprocess.run(
            [shell, '-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', str(script)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('8 updater script scenarios passed', result.stdout)


if __name__ == '__main__':
    unittest.main()
