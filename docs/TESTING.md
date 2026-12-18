# Testing MeetingScribe

## Synthetic suite

Use an isolated Windows x64 Python 3.12 environment with Tcl/Tk and PowerShell:

```powershell
python -m pip install -r requirements-test.txt
./tools/check.ps1
```

Tests use synthetic audio fixtures and mocks. They need neither downloaded speech models nor a real microphone, loopback stream, or meeting session. A working Tk desktop session is required for the interface tests. When PowerShell is unavailable, the setup resolver, updater scenarios and build-script parser checks skip.

Record the commit, OS, Python version, exact command, pass/fail counts and skips. The Windows PR workflow runs this command. The release workflow runs the same synthetic suite before the installer build. The PR job installs only the test dependencies and reports the advisory windows-fast check. Once a successful run and a failing fixture run are visible in GitHub, the maintainer can approve making that check required. Roll back by removing the requirement before reverting the workflow. Full local inference and Windows packaging are separate and use the [installer recipe](PREVIEW-BUILD.md).

## Release acceptance

Use the exact installer SHA-256 for fresh installation, closed-app update and uninstall checks. Check prerequisite handling, app startup, synthetic transcription, and preservation of recordings and settings. Never infer Windows capture, clean-PC compatibility or signing from a synthetic test pass. The [beta acceptance plan](BETA-TEST-PLAN.md) and [roadmap](ROADMAP.md) cover the wider hardware, performance and accessibility matrix.
