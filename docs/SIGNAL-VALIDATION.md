# Validation — September 16, 2026

## Private 1.1.1 interface cleanup — September 17, 2026

- Removed the workspace eyebrow, transcript subtitle, transcript editing hint,
  and sidebar edition caption selected in the user's design review.
- Hid the secondary warning row on the transcript page. Saved warnings and
  recording-time audio guidance are preserved.
- All 16 existing synthetic core/UI tests passed. A separate layout check
  confirmed the removed labels, transcript row visibility and capture guidance.
- Frozen startup verification passed; all 145 packaged native files checked x64.
- Installation requires closing the running app.

## Private 1.1.0 follow-up

- All 16 core/UI tests pass, including meeting-title changes without moving a
  recording folder, completed-title exports, close choices, and waiting for
  saved-audio completion before a save-only close.
- The frozen app initializes with the bundled runtime and model files. All 145
  packaged PE binaries checked as x64. These are private prototype checks, not
  closure of the production redistribution or hardware gates.
- A user-reported close incident was investigated locally: both saved audio
  tracks had valid lengths matching their WAV headers; a device disconnect was
  recorded. The historical freeze was not reproduced, and this UI change does
  not establish that native driver shutdown is bounded.
- Tests did not start real recording streams. No meeting content is included
  in this repository or these notes.

Status: installed; local model inference and desktop startup verified. Bluetooth meeting capture requires a first-use hardware check.

## Signal interface review build

- Signal redesign is implemented in the source app; the installed 1.0.0 application and installer remain the baseline during design review.
- Actual desktop recording and sample-transcript screens visually inspected.
- Twelve automated tests pass: the five original core tests plus seven UI regressions covering state guards, startup failure recovery, save destinations, automatic speaker selection, rename/export, new-meeting reset, and saved-meeting loading.
- Layout checked at 1060×790 and 1320×900 for ready, recording, processing, transcript, settings, and library states. Corrected compact-window clipping in the timer/help text, settings, and library footer. Controls and visible text now fit the checked bounds.
- UI tests use temporary settings and synthetic transcripts with device enumeration and Recorder mocked. Sample visual-review windows explicitly disable recording. No user's audio was captured.
- Added modules use Python's standard Tkinter only; no new runtime packages or cloud services.
- The revised interface has not yet been packaged into a new installer. Launch the source build with Start MeetingScribe Signal.cmd in the parent outputs folder.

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
