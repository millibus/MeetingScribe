# Architecture and data flow

This source map describes the recording, processing, storage and packaging boundaries.

```text
Selected Windows microphone + playback output
    -> capture.py / TimelineWriter -> local WAV tracks + meeting metadata
    -> live_transcription.py worker -> provisional local draft + speaker samples
Saved WAV tracks
    -> core.py / local_whisper.py / local_audio.py -> local final transcript
    -> speaker_notes.py -> reviewed speaker labels
    -> transcript_view.py -> user edits -> JSON / Word / text exports
```

| Component | Responsibility |
|---|---|
| `app.py`, `ui_shell.py`, `signal_theme.py` | Tk application state, navigation and Signal interface |
| `capture.py` | WASAPI device selection, microphone/loopback recording and timeline writing |
| `local_audio.py`, `local_whisper.py` | PCM WAV decoding/resampling and faster-whisper adapter without importing PyAV |
| `core.py` | Local model processing, speaker/word grouping and export paths |
| `live_transcription.py`, `live_speakers.py` | Bounded live draft, provisional voice groups and worker lifecycle |
| `speaker_notes.py`, `transcript_view.py` | Speaker-name transfer, transcript review and export edits |
| `error_report.py`, `diagnostics.py` | Local error/diagnostic artifacts; inspect before sharing |
| `packaging/` | Windows PyInstaller/NSIS recipe, prerequisite handling and notices |

## Storage and network boundaries

Development data defaults to the source directory; the frozen application defaults to local application data. A user-selected destination may be synced or shared. Settings, manifests, WAV files, transcripts, live drafts and error reports must remain outside Git. The application does not encrypt them or implement automatic retention. Users control any later export/upload.

Setup downloads dependencies and speech models. The installer bundles local models and downloads a missing Visual C++ runtime from Microsoft during setup. Runtime transcription selects local model paths; source inspection and offline configuration are not an OS-level network-isolation test.

## Failure boundaries

Recording shutdown has writer deadlines and per-track cleanup. Native audio-driver stop calls can still block. A bounded Python writer test does not establish bounded native-driver shutdown. Live draft output is provisional and separate from final transcription. Retries may replace existing transcript edits; raw audio and exported copies need preservation. See the [roadmap](ROADMAP.md) for the remaining recovery and release gates.
