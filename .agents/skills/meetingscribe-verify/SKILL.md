---
name: meetingscribe-verify
description: Verify MeetingScribe changes with synthetic tests on Windows before review.
---

Use a fresh checkout of the exact PR revision. Create an isolated Windows x64
Python 3.12 environment with Tcl/Tk, install requirements-test.txt, then run
`./tools/check.ps1` from PowerShell. Record the exit result, skipped tests and
any UI follow-up in the PR. Use the synthetic tests and mocks only. Windows on
ARM, real capture, model accuracy, and installer behavior need separate proof.
See docs/TESTING.md for release acceptance.
