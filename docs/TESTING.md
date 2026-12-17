# Testing MeetingScribe

## Synthetic suite

Use an isolated Windows x64 Python 3.12 environment with Tcl/Tk and PowerShell:

```powershell
python -m pip install -r requirements-test.txt
python -B -m unittest discover -s tests -v
python tools/check_repository.py
```

Tests use synthetic audio fixtures and mocks. They need neither downloaded speech models nor a real microphone, loopback stream, or meeting session. A working Tk desktop session is required for the interface tests. When PowerShell is unavailable, the setup resolver, updater scenarios and build-script parser checks skip.

Record the commit, OS, Python version, exact command, pass/fail counts and skips. The Windows release workflow runs this synthetic suite. Full local inference and Windows packaging are separate and use the [installer recipe](PREVIEW-BUILD.md).

## Release acceptance

Use the exact installer SHA-256 for fresh installation, closed-app update and uninstall checks. Check prerequisite handling, app startup, synthetic transcription, and preservation of recordings and settings. Never infer Windows capture, clean-PC compatibility or signing from a synthetic test pass. The [beta acceptance plan](BETA-TEST-PLAN.md) and [roadmap](ROADMAP.md) cover the wider hardware, performance and accessibility matrix.
