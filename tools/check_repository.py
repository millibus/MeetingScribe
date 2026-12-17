"""Check tracked paths and common secret patterns; never print matching secrets."""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BLOCKED_DIRS = {".venv", "venv", "__pycache__", "models", "meetings", "recordings", "build", "dist", "work", "evidence", ".live"}
BLOCKED_SUFFIXES = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".docx", ".exe", ".dll", ".pyd", ".onnx", ".bin", ".msix", ".appx", ".pfx", ".p12", ".pem", ".key", ".log", ".zip"}
BLOCKED_NAMES = {"settings.json", "meeting.json", "transcript.json", "transcript.txt", "speakers.json", "preview.json", "uninstall-files.nsh", "obsolete-files.nsh", "version.nsh", "draft-transcript.jsonl", "processing-error.json"}
BLOCKED_NAME_SUFFIXES = ("transcript.txt",)
SECRET_PATTERNS = [
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(rb"\bgithub_pat_[A-Za-z0-9_]{30,}\b"),
    re.compile(rb"\bsk-(?:proj-)?[A-Za-z0-9_-]{40,}\b"),
]


def is_blocked_path(name):
    relative = Path(name)
    parts = {part.lower() for part in relative.parts}
    lower = relative.name.lower()
    return bool(
        parts & BLOCKED_DIRS
        or relative.suffix.lower() in BLOCKED_SUFFIXES
        or lower in BLOCKED_NAMES
        or any(lower.endswith(suffix) for suffix in BLOCKED_NAME_SUFFIXES)
        or lower == ".env"
        or (lower.startswith(".env.") and lower != ".env.example")
    )


def main():
    result = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True)
    names = [name for name in result.stdout.decode("utf-8").split("\0") if name]
    problems = []
    for name in names:
        relative = Path(name)
        if is_blocked_path(name):
            problems.append((name, "private data, credential, runtime or generated-file path"))
            continue
        path = (ROOT / relative).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            problems.append((name, "missing or redirected tracked file"))
            continue
        if path.stat().st_size > 5 * 1024 * 1024:
            problems.append((name, "file exceeds 5 MiB source-artifact limit"))
            continue
        content = path.read_bytes()
        if any(pattern.search(content) for pattern in SECRET_PATTERNS):
            problems.append((name, "possible secret; value suppressed"))
    for name, reason in problems:
        print(f"FAIL: {name}: {reason}")
    if not names:
        print("FAIL: no tracked files; stage the intended source before checking")
    if problems or not names:
        return 1
    print(f"Checked {len(names)} tracked files. No prohibited paths or common secret patterns found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
