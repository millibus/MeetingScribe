# Reviewer guide

Review the exact version or commit, using [current status](CURRENT-STATUS.md) and the [test instructions](TESTING.md).

## Choose the review you can substantiate

| Review | Prerequisites | Useful result |
|---|---|---|
| Documentation/source | Exact source commit | Concrete claims checked against source and linked evidence |
| Synthetic tests | Windows Python 3.12 x64, Tk, test requirements | Exact commit, command, pass/fail count and failures |
| Windows installer | Windows, exact installer hash | Fresh install/update and startup observations for that machine |
| Real audio | Explicit consent, non-confidential practice call, declared devices | Both audio sources, routing, recovery and timing evidence |

The historical installer checks used Windows 11 ARM under x64 emulation. Intended Windows 11 x64 use still needs a declared hardware matrix. macOS tests do not demonstrate Windows UI, WASAPI capture or installer behavior. Do not install unknown packages, start model downloads or open recording streams just to review documentation.

## Setup

For source development, use Windows Python 3.12 x64 with Tcl/Tk. Run `Setup.cmd` only when dependency/model downloads are authorized, then `Start MeetingScribe.cmd`. Setup needs internet access; local transcription uses model files on disk. Exact dependencies are not fully hash-locked. For tests without model downloads, follow [TESTING.md](TESTING.md).

Use the [installer instructions](../README.md#install) and compare its SHA-256 with the checksum for the exact release. A missing Microsoft runtime can require a Microsoft download and administrator approval.

## What to verify

1. With synthetic content, check navigation, meeting naming, speaker correction, export and recovery states. Record expected and actual behavior.
2. Verify raw audio stays present after processing failure. Preserve copies of existing exports before retrying: the current retry can replace transcript text and speaker edits.
3. For separately authorized hardware tests, choose the same playback output as the meeting app and verify microphone and playback tracks independently. MeetingScribe's microphone capture does not follow the meeting app's mute button; loopback can include other apps and notifications.
4. Record Windows version/architecture, build hash, headset and routing, duration, processing time and failure symptoms. Do not attach real meeting content.

## Privacy and limitations

Audio, transcripts, speaker names, titles, device names and local error reports can be sensitive. Files are not encrypted by MeetingScribe; retention is indefinite until the user deletes files and relevant backups. Uninstall preserves meetings and settings. A synced or network destination transfers responsibility to that service; manually uploading an export to an AI assistant shares it with that service. Local processing does not guarantee complete privacy.

Open gates include native-driver shutdown, interrupted-session recovery, Bluetooth routing/reconnects, real meeting accuracy, long-session performance, accessibility, clean-machine prerequisite and uninstall behavior, signing and third-party redistribution review. The installer excludes FFmpeg/video codecs and copied Microsoft runtime DLLs.

Report ordinary bugs with a synthetic reproduction using the repository template. Use [SECURITY.md](../SECURITY.md) for sensitive reports. See [DEMO-CAPTURE.md](DEMO-CAPTURE.md) for the maintainer-owned screenshot and walkthrough procedure.
