"""Safe, local in-place Git and dependency helpers for MeetingScribe updates.

Stdlib-only so it runs with any supported Python 3.12-3.13 interpreter on
Windows or Linux without requiring third-party packages. Never resets or cleans
a dirty working tree, never kills running processes, and never touches user
recordings, settings, models, or Local AppData.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

REQUIREMENTS_STAMP_NAME = '.meetingscribe-req-sha256'

_PYTHON_EXE_RE = re.compile(r'^(?:pythonw?(?:3(?:\.\d+)?)?|pyw?)(?:\.exe)?$')
_OPTIONS_WITH_ARG = {'-W', '-X', '-Q'}


class UpdateRefusedError(RuntimeError):
    """Raised when a safety check refuses to modify the checkout."""


def split_windows_cmdline(cmdline: str | None) -> list[str]:
    """Split a Windows command line into arguments while keeping backslashes."""
    if not cmdline:
        return []
    tokens: list[str] = []
    current: list[str] = []
    in_quotes = False
    i = 0
    length = len(cmdline)
    while i < length:
        ch = cmdline[i]
        if ch == '"':
            if in_quotes and i + 1 < length and cmdline[i + 1] == '"':
                current.append('"')
                i += 2
                continue
            in_quotes = not in_quotes
            i += 1
            continue
        if ch.isspace() and not in_quotes:
            if current:
                tokens.append(''.join(current))
                current = []
            i += 1
            continue
        current.append(ch)
        i += 1
    if current:
        tokens.append(''.join(current))
    return tokens


def _normalize_path_text(value: str) -> str:
    return value.replace('\\', '/').rstrip('/').lower()


def _is_absolute_path_text(value: str) -> bool:
    if value.startswith(('/', '\\')):
        return True
    return len(value) >= 2 and value[0].isalpha() and value[1] == ':'


def is_meetingscribe_process(
    name: str | None,
    cmdline: str | None,
    repo_root: Path | str | None = None,
) -> bool:
    """Return True if a process looks like a running MeetingScribe instance."""
    exe = (name or '').strip().lower()
    if exe in ('meetingscribe.exe', 'meetingscribe'):
        return True
    if not _PYTHON_EXE_RE.fullmatch(exe):
        return False
    tokens = split_windows_cmdline(cmdline)
    if len(tokens) < 2:
        return False

    script_arg = None
    idx = 1
    while idx < len(tokens):
        token = tokens[idx]
        if token == '--':
            if idx + 1 < len(tokens):
                script_arg = tokens[idx + 1]
            break
        if token in ('-c', '-m') or token.startswith(('-c', '-m')):
            return False
        if token in _OPTIONS_WITH_ARG:
            idx += 2
            continue
        if token.startswith('-'):
            idx += 1
            continue
        script_arg = token
        break

    if not script_arg:
        return False
    basename = re.split(r'[\\/]', script_arg)[-1].lower()
    if basename != 'app.py':
        return False
    if repo_root is None:
        return True
    if not _is_absolute_path_text(script_arg):
        return True

    norm_script = _normalize_path_text(script_arg)
    norm_repo_app = _normalize_path_text(str(repo_root)) + '/app.py'
    if norm_script == norm_repo_app:
        return True
    return 'meetingscribe' in norm_script


def find_running_meetingscribe(
    processes,
    repo_root: Path | str | None = None,
    ignore_pids=(),
) -> list[dict]:
    """Filter a list of process dicts to running MeetingScribe instances."""
    ignored = {int(pid) for pid in ignore_pids if pid is not None}
    matches: list[dict] = []
    for proc in processes:
        pid = proc.get('pid', proc.get('ProcessId'))
        if pid is not None and int(pid) in ignored:
            continue
        name = proc.get('name', proc.get('Name')) or ''
        cmdline = proc.get('cmdline', proc.get('CommandLine'))
        if is_meetingscribe_process(name, cmdline, repo_root=repo_root):
            matches.append({'pid': pid, 'name': name, 'cmdline': cmdline or ''})
    return matches


def ensure_no_running_meetingscribe(
    processes,
    repo_root: Path | str | None = None,
    ignore_pids=(),
) -> None:
    """Refuse to update while MeetingScribe is running; never force-kill it."""
    matches = find_running_meetingscribe(
        processes,
        repo_root=repo_root,
        ignore_pids=ignore_pids,
    )
    if not matches:
        return
    summary = ', '.join(
        f"{item['name']} (PID {item['pid']})" if item['pid'] is not None else item['name']
        for item in matches
    )
    raise UpdateRefusedError(
        f'MeetingScribe is currently running ({summary}). '
        'Close MeetingScribe first so any active recording is saved safely, then retry Update.cmd.'
    )


def _validate_git_ref_arg(value: str, label: str) -> str:
    cleaned = (value or '').strip()
    if not cleaned:
        raise UpdateRefusedError(f'Git {label} name must not be empty.')
    if cleaned.startswith('-') or '..' in cleaned or any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        raise UpdateRefusedError(f'Invalid Git {label} name: {value!r}.')
    return cleaned


def _run_git(repo: Path, args: list[str], git_exe: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [git_exe, *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        check=False,
    )


def git_update(
    repo: Path | str,
    branch: str = 'main',
    remote: str = 'origin',
    git_exe: str | None = None,
) -> dict:
    """Safely fetch and fast-forward pull a clean checkout on the expected branch."""
    repo_path = Path(repo)
    branch = _validate_git_ref_arg(branch, 'branch')
    remote = _validate_git_ref_arg(remote, 'remote')

    resolved_git = git_exe or shutil.which('git')
    if not resolved_git:
        raise UpdateRefusedError(
            'Git was not found on PATH. Install Git for Windows and retry Update.cmd.'
        )

    inside = _run_git(repo_path, ['rev-parse', '--is-inside-work-tree'], resolved_git)
    if inside.returncode != 0 or inside.stdout.strip().lower() != 'true':
        raise UpdateRefusedError(
            'This folder is not a Git repository. Clone MeetingScribe with Git before using Update.cmd.'
        )

    current_branch_proc = _run_git(repo_path, ['symbolic-ref', '--quiet', '--short', 'HEAD'], resolved_git)
    if current_branch_proc.returncode != 0 or not current_branch_proc.stdout.strip():
        raise UpdateRefusedError(
            f"Repository is in a detached HEAD state. Check out '{branch}' manually before updating."
        )
    current_branch = current_branch_proc.stdout.strip()
    if current_branch != branch:
        raise UpdateRefusedError(
            f"Current Git branch is '{current_branch}', expected '{branch}'. "
            f"Switch to '{branch}' or run Update.ps1 -Branch {current_branch}."
        )

    status_proc = _run_git(repo_path, ['status', '--porcelain'], resolved_git)
    if status_proc.returncode != 0:
        detail = (status_proc.stderr or status_proc.stdout).strip()
        raise UpdateRefusedError(f'Could not inspect Git working tree status: {detail}')
    dirty_lines = [line for line in status_proc.stdout.splitlines() if line.strip()]
    if dirty_lines:
        preview = '\n'.join(f'  {line}' for line in dirty_lines[:10])
        if len(dirty_lines) > 10:
            preview += f'\n  ... and {len(dirty_lines) - 10} more'
        raise UpdateRefusedError(
            'Local uncommitted changes were detected. Update refused so your edits are never overwritten:\n'
            f'{preview}\n'
            'Commit, stash, or revert them manually, then retry Update.cmd.'
        )

    remote_proc = _run_git(repo_path, ['remote', 'get-url', '--', remote], resolved_git)
    if remote_proc.returncode != 0:
        raise UpdateRefusedError(f"Git remote '{remote}' is not configured in this checkout.")

    before_full_proc = _run_git(repo_path, ['rev-parse', 'HEAD'], resolved_git)
    before_short_proc = _run_git(repo_path, ['rev-parse', '--short', 'HEAD'], resolved_git)
    if before_full_proc.returncode != 0 or before_short_proc.returncode != 0:
        raise UpdateRefusedError('Could not determine the current Git commit.')
    before_full = before_full_proc.stdout.strip()
    before_short = before_short_proc.stdout.strip()

    fetch_proc = _run_git(repo_path, ['fetch', remote], resolved_git)
    if fetch_proc.returncode != 0:
        detail = (fetch_proc.stderr or fetch_proc.stdout).strip()
        raise UpdateRefusedError(
            f"Could not fetch from remote '{remote}'. "
            f'Check your internet connection or Git credentials and retry.\n{detail}'
        )

    pull_proc = _run_git(repo_path, ['pull', '--ff-only', remote, branch], resolved_git)
    if pull_proc.returncode != 0:
        detail = (pull_proc.stderr or pull_proc.stdout).strip()
        raise UpdateRefusedError(
            f"Fast-forward pull from '{remote}/{branch}' failed. "
            'Local history may have diverged; no local commits were overwritten. '
            f'Reconcile manually, then retry.\n{detail}'
        )

    after_full_proc = _run_git(repo_path, ['rev-parse', 'HEAD'], resolved_git)
    after_short_proc = _run_git(repo_path, ['rev-parse', '--short', 'HEAD'], resolved_git)
    if after_full_proc.returncode != 0 or after_short_proc.returncode != 0:
        raise UpdateRefusedError('Could not determine the updated Git commit.')
    after_full = after_full_proc.stdout.strip()
    after_short = after_short_proc.stdout.strip()

    return {
        'branch': branch,
        'remote': remote,
        'before': before_short,
        'after': after_short,
        'updated': before_full != after_full,
    }


def requirements_sha256(repo: Path | str) -> str:
    """Compute the SHA-256 hex digest of requirements.txt."""
    req_path = Path(repo) / 'requirements.txt'
    if not req_path.is_file():
        raise UpdateRefusedError(f'requirements.txt was not found at {req_path}.')
    return hashlib.sha256(req_path.read_bytes()).hexdigest()


def requirements_stamp_path(venv_dir: Path | str) -> Path:
    """Return the untracked dependency hash stamp path inside .venv."""
    return Path(venv_dir) / REQUIREMENTS_STAMP_NAME


def check_dependencies_needed(
    repo: Path | str,
    venv_dir: Path | str,
    force_reinstall: bool = False,
) -> dict:
    """Determine whether pip install -r requirements.txt must run."""
    current_hash = requirements_sha256(repo)
    venv_path = Path(venv_dir)
    stamp_path = requirements_stamp_path(venv_path)
    recorded_hash = None
    if stamp_path.is_file():
        recorded_hash = stamp_path.read_text(encoding='utf-8').strip().lower() or None

    if force_reinstall:
        needs_install, reason = True, 'forced'
    elif not venv_path.is_dir():
        needs_install, reason = True, 'venv_missing'
    elif recorded_hash is None:
        needs_install, reason = True, 'stamp_missing'
    elif recorded_hash != current_hash:
        needs_install, reason = True, 'requirements_changed'
    else:
        needs_install, reason = False, 'up_to_date'

    return {
        'needs_install': needs_install,
        'reason': reason,
        'current_hash': current_hash,
        'recorded_hash': recorded_hash,
        'stamp_path': str(stamp_path),
    }


def record_requirements_stamp(repo: Path | str, venv_dir: Path | str) -> str:
    """Write the current requirements.txt SHA-256 stamp inside .venv."""
    venv_path = Path(venv_dir)
    if not venv_path.is_dir():
        raise UpdateRefusedError(f'Virtual environment directory does not exist: {venv_path}.')
    digest = requirements_sha256(repo)
    stamp_path = requirements_stamp_path(venv_path)
    temp_path = stamp_path.with_name(stamp_path.name + '.tmp')
    temp_path.write_text(digest + '\n', encoding='utf-8')
    temp_path.replace(stamp_path)
    return digest


def _cmd_git_update(args) -> int:
    result = git_update(args.repo, branch=args.branch, remote=args.remote)
    if result['updated']:
        print(f"Updated {result['branch']}: {result['before']} -> {result['after']}.")
    else:
        print(f"Already up to date on {result['branch']} ({result['after']}).")
    return 0


def _cmd_check_deps(args) -> int:
    info = check_dependencies_needed(args.repo, args.venv, force_reinstall=args.force)
    if info['needs_install']:
        print(f"Dependency install required ({info['reason']}).")
        return 2
    print('Python dependencies are up to date (requirements.txt unchanged).')
    return 0


def _cmd_record_deps(args) -> int:
    digest = record_requirements_stamp(args.repo, args.venv)
    print(f'Recorded requirements.txt SHA-256 ({digest[:12]}...) in .venv.')
    return 0


def _cmd_check_running(args) -> int:
    if args.processes_json == '-':
        raw = sys.stdin.read()
    else:
        raw = Path(args.processes_json).read_text(encoding='utf-8')
    parsed = json.loads(raw) if raw.strip() else []
    if isinstance(parsed, dict):
        parsed = [parsed]
    ignore = set(args.ignore_pid or [])
    ignore.add(os.getpid())
    ensure_no_running_meetingscribe(parsed, repo_root=args.repo, ignore_pids=ignore)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='MeetingScribe local in-place update helpers.')
    subparsers = parser.add_subparsers(dest='command', required=True)

    git_parser = subparsers.add_parser('git-update')
    git_parser.add_argument('--repo', required=True)
    git_parser.add_argument('--branch', default='main')
    git_parser.add_argument('--remote', default='origin')
    git_parser.set_defaults(func=_cmd_git_update)

    deps_parser = subparsers.add_parser('check-deps')
    deps_parser.add_argument('--repo', required=True)
    deps_parser.add_argument('--venv', required=True)
    deps_parser.add_argument('--force', action='store_true')
    deps_parser.set_defaults(func=_cmd_check_deps)

    record_parser = subparsers.add_parser('record-deps')
    record_parser.add_argument('--repo', required=True)
    record_parser.add_argument('--venv', required=True)
    record_parser.set_defaults(func=_cmd_record_deps)

    running_parser = subparsers.add_parser('check-running')
    running_parser.add_argument('--repo', default=None)
    running_parser.add_argument('--processes-json', default='-')
    running_parser.add_argument('--ignore-pid', type=int, action='append', default=[])
    running_parser.set_defaults(func=_cmd_check_running)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except UpdateRefusedError as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
