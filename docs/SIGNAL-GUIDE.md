# MeetingScribe

## Private Signal 1.1.0 update

This personal review update uses the same installed executable path as 1.0.0,
so existing taskbar and Start menu shortcuts open Signal after installation.
It is not a production release or a public distribution approval.

- Edit the meeting title while recording or reviewing a completed transcript.
  The displayed/saved title updates; the folder name remains unchanged so open
  audio files are not moved. Title editing pauses during transcription.
- Closing during recording offers Yes (save, transcribe, then close), No (save
  audio and close), and Cancel (continue recording).
- Closing during processing can schedule automatic close when processing ends.
  A processing failure keeps the window open for recovery.
- This update still transcribes after recording; there is no live transcript.
  Speaker names require assigning a name to an identified transcript turn.

The retained 1.0.0 installer remains a rollback artifact. Older instructions below
describe the original source-preview arrangement where applicable.

A Windows desktop app for recording both sides of a Teams meeting, transcribing locally, and saving speaker-labelled Word and text files for manual upload to Copilot. No Teams integration or API key.

## Signal interface review

The source app now implements the Signal dark design. Open **Start MeetingScribe Signal.cmd** in the parent outputs folder (or **Start MeetingScribe.cmd** here) to use it on this PC. The installed 1.0.0 app and its single-file installer remain the baseline while the redesign is reviewed.

- Separate recording and transcript workspaces, with teal microphone and violet meeting-audio meters.
- Automatic speaker detection is now shown as **Automatic**, with explicit counts available in the dropdown.
- A wrapped conversation reader supports speaker renaming, text correction, keyboard selection, and Word/text exports.
- **Recordings** lists meetings in your selected save location. **Open from folder…** opens meetings saved elsewhere.
- **Settings** explains audio selection and keeps the destination for new meetings separate from the current meeting folder.
- The waveform is decorative while idle; during recording, movement is driven by the captured audio levels. There is no live transcription or cloud service.

## Single-file installer

Use **MeetingScribe-Setup-1.0.0.exe** in the parent outputs folder to install or share the app. It includes the runtime and local speech models and creates Start menu and optional desktop shortcuts. No separate Python install or model download is needed. It installs for the current Windows user.

After launch, right-click the app's taskbar icon and choose **Pin to taskbar**. Windows requires this user action; setup does not force a pin. The installed app defaults to **Local AppData/MeetingScribe/Meetings**, avoiding Documents folders redirected to OneDrive, and remembers a different folder chosen using Save location. Settings live in Local AppData/MeetingScribe, separate from program files. Uninstall removes program-owned files and shortcuts, retaining meetings and settings.

The installer is unsigned and targets Windows x64. The standalone app also passed local transcription under x64 emulation on this Windows 11 ARM PC. Other PCs and headset models still need their own short recording check. The source-version instructions below remain available for development.

## Current status

**Installed on this PC.** The libraries and local models are ready, desktop startup works, and a 40-second synthetic conversation passed local transcription, two-speaker separation, microphone labelling, and Word/text export. The earlier Tcl/Tk error was confined to the restricted execution environment; normal desktop initialization passes. Bluetooth capture still needs a short test with your connected headset. See `VALIDATION.md` for the checks completed.

## Install and open

1. Setup is already complete on this PC. For a future reinstall, double-click **Setup.cmd**. This installs dependencies in `.venv` inside this folder and downloads an English Whisper model plus two speaker models into `models`. Allow several minutes and approximately 2 GB of free disk space for the environment and models, plus space for recordings. Internet is needed for this step only.
2. Double-click **Start MeetingScribe.cmd**.
3. Join Teams and connect your headset first. Select your headset microphone, and select the **same playback device that Teams uses** for Meeting audio. Refresh devices after connecting/changing a headset.
4. Enter a meeting title. Leave Other speakers on **Automatic**, or choose the number of other people expected to speak. This excludes you; it is a clustering hint, not a participant roster. The installed 1.0.0 interface represents Automatic as 0.
5. Click **Start recording**. Check that Your microphone responds when you speak and Meeting audio responds when someone else speaks. Only clicking Start activates recording.
6. Click **Finish & transcribe**. Keep the app open while it processes locally; long meetings can take considerable time on a CPU.
7. Select a transcript turn and click **Rename speaker** to replace all occurrences of that label. Double-click a turn or choose **Edit text** to correct it. Arrow keys select turns and Enter opens correction. Edits are saved automatically.
8. Click **Show files**. Add `transcript.docx` or `transcript.txt` to Copilot yourself.

The installed app saves to `Local AppData/MeetingScribe/Meetings` by default; the source version uses `Meetings` beside the app. Change it using **Save location**. Each meeting keeps `microphone.wav`, `meeting.wav`, `meeting.json`, `transcript.json`, `transcript.txt`, and `transcript.docx`. Nothing is deleted automatically. If your chosen folder is synced by OneDrive or another service, that service can upload the files independently of this app.

## Short first-use check

Record a 30–60 second test meeting. Speak yourself, then have two other people speak separately. Check both meters, finish, and verify the transcript has your voice as You plus distinct labels for the others. Open the Word document and check that the timestamps follow the conversation. Bluetooth devices may change profiles when a call begins, which is why you should join Teams before selecting devices. If one meter stays silent, finish the test and select the correct device before recording again.

## Recovery and limits

- **Recordings → Open from folder…** opens `meeting.json` or `transcript.json` from a meeting folder. **Transcribe / retry** reprocesses the retained WAV files. Reprocessing replaces speaker renames and text corrections after confirmation.
- Audio is written continuously with updated WAV headers, so already-written audio can usually be recovered after an interrupted session. Files may still be incomplete after hardware, disk, or power failure.
- An inactive device or write failure stops recording and reports the problem. The app does not silently switch devices. Reconnect, refresh devices, and start a new recording. A silence notice is also shown after 20 seconds without an audible signal; normal quiet periods can trigger it.
- This version transcribes **English**, uses the CPU, and supports sessions up to **three hours** (shorter at unusually high sample rates to stay within the WAV size limit). It saves two PCM audio tracks; disk use depends on the device sample rate (roughly 1–1.4 GB/hour combined for common stereo formats).
- Loopback capture records **all sound played through the selected output**, including notifications and other applications. It does not isolate the Teams process.
- Speaker labels are voice-based estimates and never fetch Teams participant names. Short turns, similar voices, background noise, and overlapping speech can cause errors. Uncertain and overlapping labels are retained for review.
- Your microphone is labelled You even if another person near that microphone speaks. Use headphones to avoid recording remote voices on both tracks. The microphone is independent of Teams mute: it can record you even when you are muted in Teams.
- The app stays open during processing and does not currently offer cancellation. It does not join meetings, provide summaries, or send anything to Copilot.
- Local inference uses explicit local model paths and Hugging Face offline mode. Only Setup downloads models/packages. No app telemetry or upload code is included.

## Implementation and model sources

- [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch): Windows WASAPI microphone and loopback capture.
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper): CPU int8 transcription with the small.en model, word timestamps and voice activity filtering.
- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx): local speaker segmentation and clustering using its published pyannote segmentation and NeMo English TitaNet embedding models. Models are downloaded from the project's release assets; their source URLs and local hashes are recorded in `models/ready.json`.
- Tkinter interface and python-docx export. Dependencies are isolated and the installed versions are saved after setup.

Run tests with `.venv\Scripts\python.exe -m unittest discover -s tests -v` after setup. Tests use generated audio and transcript fixtures; they do not activate the microphone.
