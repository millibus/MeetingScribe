# Validation — September 16, 2026

Status: installed; local model inference and desktop startup verified. Bluetooth meeting capture requires a first-use hardware check.

## Passed

- Dependencies installed in this app's isolated .venv; exact versions are in installed-versions.txt.
- English small.en transcription, pyannote segmentation, and NeMo TitaNet speaker models downloaded and loaded successfully. Sources and hashes are in models/ready.json.
- Five automated tests covering speaker assignment, chronological ordering, Unicode Word/text/JSON export, preservation of silence, and duplicate-buffer trimming.
- Python and PowerShell syntax validation.
- Desktop initialization, audio device enumeration, and disabled controls while busy. The earlier Tcl/Tk error does not occur outside the restricted execution sandbox.
- Desktop window opened and visually inspected. Reduced the transcript table's requested height so bottom controls fit.
- End-to-end inference on a 40.386-second synthetic conversation generated using offline Windows David and Zira voices. Recognized budget/deadline/report phrases, assigned remote voices Speaker 1 and Speaker 2 consistently across repeated turns, labelled the separate microphone fixture You, and exported Word, text and JSON.
- Python socket connections were rejected during inference; the test completed with local models. This check is not an OS-level network audit.

No user's microphone or meeting audio was recorded in these tests.

## Still requires the user's hardware

- No Bluetooth headset was present in the available WASAPI devices during setup. Devices found: Brio 101 microphone, Qualcomm microphone array, Qualcomm speakers, and external-display audio.
- Real simultaneous microphone and loopback recording, Bluetooth profile changes/disconnects, and hardware timing synchronization remain unverified.
- Synthetic speech success is not a benchmark for real meeting accuracy. Overlapping voices, noise, and similar voices can cause errors.

## First-use check

Connect the headset and join Teams, then click Refresh devices. Select the same playback device used in Teams plus your microphone. Record a short test conversation, check both meters, finish, and review the resulting transcript before relying on the app for a full meeting.

## Single-file installer verification

- Built MeetingScribe-Setup-1.0.0.exe (591,267,539 bytes; approximately 591 MB), containing the application, local models, runtime and third-party notices. No personal recordings or settings were included.
- Checked every packaged EXE, DLL and PYD for x64 architecture. Replaced host ARM64 runtime files with Microsoft's signed x64 runtime files.
- Installer completed for the current user in 12.8 seconds, with exit code 0.
- Confirmed desktop and Start menu shortcuts.
- Confirmed installed-copy desktop startup and offline synthetic conversation transcription, speaker labels and exports. No microphone was recorded.
- Program location: Local AppData/Programs/MeetingScribe. Settings are separate in Local AppData/MeetingScribe; new installations default to Local AppData/MeetingScribe/Meetings for meetings.
- Uninstall script enumerates exact application files and removes empty program directories; no recursive deletion of the installation tree. Uninstall was not executed on the user's installed copy.
- Taskbar pinning is left to the Windows user action: right-click the running installed app's taskbar icon, then Pin to taskbar. No forced pin or policy changes were made.
- Installer is unsigned. Cross-PC installation and real Bluetooth capture remain untested.
- SHA-256: 58f615540d09b273d543bc917c4be6903c5f23ae8bddb6f790629946d68eeb62

- Final packaging update uses an unsynced Local AppData recordings folder because the Windows Documents known folder on this PC redirects to OneDrive. Users may still choose another folder explicitly.
