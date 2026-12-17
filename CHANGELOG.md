# Change history
## 1.3.0

- Improve recording shutdown, interrupted-session recovery, privacy controls, and setup reliability (#21).
- Refine the Signal layout, navigation, and Tk controls (#22).
- Add safety checks and in-place Windows update helpers for source checkouts and installed copies (#23).
- Remove obsolete first-party source comments (#25).
- Validate model downloads against pinned hashes and fix six reliability findings (#26).
- Switch MeetingScribe source and the installer license page to MIT. Add a clean-history source export and a Windows installer release workflow.

- Hide the app window from screen sharing and screenshots by default. The Settings checkbox turns this off, and a saved choice is kept. If Windows can't hide the window, Settings shows a warning that it can still be captured, and the unchosen default is unchecked.

## 1.2.3-preview — October 1, 2026

- Decode/resample recorded PCM WAV audio locally without shipping PyAV, FFmpeg or video codecs; pin the Whisper adapter and SciPy resampler.
- Bound disk-writer shutdown, close WAV handles after padding failures, and attempt cleanup for both tracks. Incomplete saving is marked interrupted and does not start automatic transcription.
- Preserve the local transcription, live speaker-name fields, named Word/text exports and manual update workflow.


## 1.2.2-preview

- Detect provisional live remote speakers locally and add editable name fields beside the draft as voices appear. Names update visible text immediately and save per meeting during recording.
- Transfer names to the final voice groups using timed samples, preserving generic labels and review notes when names conflict or samples are ambiguous. No cross-meeting voice profiles are saved.
- Keep transcription local and the existing manual Copilot workflow. No API key setting, OpenRouter integration or cloud summary was added.

## 1.2.1-preview

- Word and text exports use `<meeting name> TRANSCRIPT.docx` and `.txt`. Windows-unsafe characters are replaced, long paths shortened, and previous exports preserved. The internal `transcript.json` filename stays stable for editing/recovery.
- 30 mock/synthetic tests passed, including filename safety, title changes, Word/text contents and preservation of earlier exports. No live capture was performed.

## 1.2.0-preview


- Local live draft below the recording controls, using bounded chunks of saved audio in a separate process. Preview is optional and does not replace the final transcript.
- Removed the right-hand help column. Live labels distinguish the microphone (You) from Meeting audio; individual speaker labels still require final processing.
- Preserve the Bluetooth device re-resolution and channel fallback from the separately built 1.1.2 audio fix.
- Save local processing failure reports and explain how to retry saved recordings.
- Refuse installer overwrite when the existing executable is locked. This does not provide a transactional upgrade or replace all production release gates.
- Centralize app/installer version numbers. Frozen diagnostics include the executable hash.

## 1.1.2-audio-fix — historical separate build

Bluetooth device re-resolution and channel fallback were delivered outside the Git worktrees. The installed executable matches that staged build. Its title still showed an older version. Capture changes are preserved in 1.2.0; the older UI copy is not carried forward.

## 1.1.1-preview

Removed secondary transcript captions and sidebar edition text. Commit: 0d28581.

## 1.1.0-preview

Signal UI with editable meeting title and explicit save/close choices. Commits: 64fcf41 and 6e49a2e.
