# MeetingScribe roadmap

MeetingScribe targets local Windows 11 x64 recording and speaker-labelled English transcription. See [current status](CURRENT-STATUS.md) for the current version and [the beta acceptance plan](BETA-TEST-PLAN.md) for the hardware and quality matrix. Windows on ARM under x64 emulation and other Windows configurations need separate validation.

## Reliability and recovery

- Exercise simultaneous microphone and playback capture with a declared device matrix, including profile changes, disconnects, sleep, overload and long sessions.
- Verify native driver shutdown, partial-session recovery and storage failure handling. Preserve recorded audio and prior transcript edits on failure or retry.
- Check application states and diagnostics against synthetic fixtures before using real devices.

## Quality and performance

- Use a consented reference corpus to measure word error rate, diarization error, timing, peak memory and storage growth on declared hardware.
- Verify boundary versus overlap speaker assignment, quiet and short speech, and editable speaker names.
- Run keyboard, focus, high contrast, screen reader and 125–200% display-scaling checks.

## Release gates

| Area | Evidence needed |
|---|---|
| Capture and recovery | Bounded shutdown, per-track cleanup, partial-file recovery, long-run synchronization and device/storage fault tests |
| Transcript quality and performance | Reference-corpus results, peak memory and timing at supported meeting lengths, and documented limitations |
| Interface and accessibility | Windows visual acceptance and keyboard, scaling and accessibility evidence |
| Redistribution | Exact binary and model origins, checksums, applicable terms, notices and any corresponding-source obligations |
| Packaging and updates | Hosted build with exact artifact hashes, clean-Windows startup, synthetic inference, prerequisite failure/cancellation, update and uninstall with user data preserved |
| Privacy | Accurate storage, recording guidance, diagnostics, retention and network disclosures |
| Publication | Review the exact tagged artifact and draft release against the [launch checklist](PUBLIC-LAUNCH.md) |

Record date, source commit, artifact hashes, OS and test configuration, exact procedure, outcome and remaining limits. The MIT + No Claude (see LICENSE.txt) source license does not resolve third-party payload obligations. The current build recipe uses an unsigned installer.
