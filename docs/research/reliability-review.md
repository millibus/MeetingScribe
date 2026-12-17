# MeetingScribe reliability review

Reviewed 2026-09-16. Scope: read-only inspection of the existing prototype, rerun of its five tests, and isolated fault probes using fake workers/writers. No microphone or loopback device was opened; no models, installer, installed application, or UI-fork source was changed.

**Conclusion:** the prototype demonstrates local inference and export, but does not yet establish reliable meeting capture or safe failure recovery. Make recording shutdown/recovery the first engineering milestone. Do not advertise three-hour sessions, broad Bluetooth compatibility, or measured transcription accuracy until the acceptance matrix below is complete.

## Evidence that exists

| Evidence | What it establishes | What it does not establish |
|---|---|---|
| Five tests in `tests/test_core.py`, rerun successfully during this review in 0.140s | Transcript helper behavior, Unicode export, simple timeline silence padding and duplicate-buffer trimming | Real WASAPI callbacks, record/stop state transitions, storage failures, crashes, or multi-hour drift |
| `work/speech-test/meeting/transcript.json` | A saved five-row synthetic result with Speaker 1, Speaker 2, and You | Real meeting accuracy, automatic cluster-count accuracy, simultaneous speech, or headset capture |
| `work/packaging/frozen-test.json`, `installed-test.json`, and `x64-test.json` | Reports of UI startup and a five-row, three-label inference run in staged/installed frozen builds | Cryptographic identity of the exact build under test; each report lacks a build/model hash and fixture identity |
| `work/packaging/installed-final-test.json` | `passed: true`, frozen app, and `ui_loaded: true` | This final report contains no speaker/row fields and is startup-only evidence. Do not attach earlier inference results to the final installer hash as if that exact artifact was tested. |
| `VALIDATION.md` lines 18–22 and 38 | Explicit disclosure that actual Bluetooth capture, simultaneous capture synchronization, and cross-PC installation remain unverified | These are outstanding validations, not passed tests. |
| `diagnostics.py` lines 29–36 | Python socket methods are replaced during the optional inference check | Native-library networking or an OS-level offline audit. Its label assertion is not an accuracy benchmark, and the fixture run forces two remote clusters. |

## Prioritized findings

### R1 — High: stop can remain blocked indefinitely when a writer stalls

`capture.py` lines 148–156 loops while the writer is alive, attempting to place a sentinel in its bounded queue. The advertised ten-second `thread.join` timeout is after that loop. If storage stalls while the queue remains full, the loop never reaches the timeout. The UI sets itself busy during stop and disallows closing while busy (`app.py` lines 204–224 and 374–378).

**Evidence:** isolated fake-worker probe kept the stop call blocked after 0.65s. Code inspection establishes that the full-queue loop has no overall deadline; the probe does not claim to simulate a particular physical disk failure.

**Fix direction:** a bounded stop state machine, explicit cancellation/deadline, independent per-source cleanup, and a recoverable incomplete-recording result. A stuck writer must not make a UI lifecycle decision impossible. Consider a separate capture worker process if native I/O cannot be interrupted safely.

**Acceptance:** with a full queue and a writer blocked until a test event, stop returns or reports a recoverable timeout within its documented deadline; UI remains responsive; the healthy track finalizes; no false “complete” state; after unblocking, no worker writes into a new recording or closed file.

### R2 — High: one close failure skips remaining cleanup

`TimelineWriter.close` pads before closing without a `finally` (`capture.py` lines 38–40). `Recorder.stop` calls each writer's close without per-source exception isolation; a failure at line 160 skips the other writer and `audio.terminate()` at lines 161–162. This is especially relevant after disk exhaustion: padding attempts another write into the same failed storage. The UI then clears its recorder reference on `stop_failed` (`app.py` lines 350–355), which makes a retained resource difficult to recover through the interface.

**Evidence:** synthetic first-writer close failure produced only `microphone:close`; the second writer was not closed and audio termination was not called.

**Acceptance:** inject failure during either writer's data write, padding, close, stream stop, and manifest save. Every independent cleanup action must be attempted, all failures preserved, already-written audio retained, and the UI must report exactly which tracks remain usable. A second stop/cleanup attempt must be safe.

### R3 — High validation gap: the main product promise has no hardware acceptance evidence

Capture opens each selected device by its enumerated index and chosen default rate/channels (`capture.py` lines 76–80 and 118–123). Settings restore devices by display name; if a saved name is absent, refresh picks the first available name (`app.py` lines 145–154). No endpoint identity or device-change subscription is present. A stale index between refresh and start, identical names, Bluetooth profile transitions, or Teams changing output therefore need explicit testing. The prototype intentionally stops rather than automatically changing devices when an inactive stream is detected.

`health()` checks queued errors and `is_active()` only (lines 128–137). Callback recency is tracked but used solely for meters. The 20-second no-signal notice is reasonable for a prototype, but cannot distinguish intentional silence from a wrong output route; it is not evidence that both sides were captured. A live loopback stream with no rendered audio may legitimately produce no callbacks, so a future watchdog must not equate every quiet period with failure.

**Acceptance:** consenting test sessions on Windows 11 x64 and ARM/x64 emulation, at least two Bluetooth headset families and one USB headset; join-before/start-before-call; profile change; reconnect; playback route change; duplicate display names; sleep/resume; selected device disappearing between refresh and Start. Require both tracks, timestamp alignment measured with known markers, visible actionable status, and preserved prior audio after every injected failure. Test Teams mute separately because the app's independent microphone continues recording by design.

### R4 — High validation gap: long sessions are a limit, not a tested capacity

The recorder caps sessions at three hours or below the PCM WAV limit (`capture.py` lines 66–69). Transcription decodes a complete source into memory and diarizes it as one array (`core.py` lines 131 and 152). Three hours of 16 kHz mono float32 samples alone is about 691 MB, before model memory, native copies, diarization intermediates, Whisper features, and output. Sources are processed sequentially, which helps, but no peak-memory, throughput, or thermal measurement exists. The transcription thread has no cancellation/checkpoints (`app.py` lines 238–244; README line 43).

**Acceptance:** 30-minute, one-hour, and three-hour synthetic speech/silence fixtures on declared minimum RAM/CPU, with peak private bytes, processing time, UI responsiveness, and output duration/timestamps recorded. Run real capture soak tests for cross-device drift and storage growth separately. Simulate low-memory and low-disk outcomes; establish a practical supported duration from results. Require cancellation/resumption or an explicit recoverable restart experience before long sessions are a selling point.

### R5 — Medium, reproduced: sequential speaker changes are labelled as overlap

`assign_speaker` (`core.py` lines 35–48) calls a word “Overlapping speakers” if a second speaker occupies enough of that word's interval. That is not equivalent to the two speaker turns overlapping each other. A word from 1.9–2.1 seconds spanning consecutive turns Speaker 1 (0–2) and Speaker 2 (2–4) receives “Overlapping speakers” even though the turns never overlap. The existing overlap test covers only truly concurrent turns.

**Fix direction:** distinguish uncertain assignment at a boundary from actual temporal overlap. Preserve source/turn confidence so reviewers can understand ambiguity. Labels are not participant identities: the microphone is always You, and the diarizer only estimates remote clusters.

**Acceptance:** consecutive speaker boundaries, small timestamp offsets, genuine overlapping intervals, tiny incidental overlaps, silent gaps, and zero-length words. Add a consented multi-speaker evaluation set for word error rate and diarization error, including short turns, similar voices, accents, noise, and cross-talk. Keep automatic cluster count and fixed count as separate benchmark cases. Do not infer real-world accuracy from two synthetic voices.

### R6 — Medium: recovery and save status need stronger contracts

JSON is written through a temporary file and replaced, and JSON precedes Word/text export (`core.py` lines 22–27 and 66–97), which are useful protections. However, these are separate file commits, with no generation manifest. A locked Word document can leave JSON/text newer than Word. `app.py` lines 260–261 says edits are retained in JSON for any export exception, even if the JSON write itself failed. Reprocessing also replaces the canonical transcript; errors after JSON commit can leave an older transcript in the UI. The meeting manifest is only transitioned to “recorded,” with no durable processing/export status or model/settings provenance.

**Acceptance:** locked Word, access denied on JSON, full disk at each export step, termination between each replace, reopening an interrupted recording/transcription, and retry after partial success. Display per-file success accurately; never claim a failed JSON save succeeded. Preserve the previous edited transcript until a new generation is committed and make recovery discoverable on startup. Add schema/version, source identity, inference settings, model/build IDs, and generation ID to the durable record.

### R7 — Medium validation gap: installation lifecycle is not a release test

The installer copies files directly into the destination (`packaging/installer.nsi` lines 49–65) without an explicit application-in-use check, transactional upgrade, or rollback. Uninstall uses an exact generated file list, which is safer for preserving user recordings, but an upgrade's new uninstall list may not cover obsolete prior-version files. Installed startup on this one Windows 11 ARM machine is not an OS/CPU support matrix.

**Acceptance:** clean non-admin install, upgrade from prior version with app open/closed, interrupted installation, failed extraction, repair/reinstall, uninstall with recordings and user-added files present, and reinstall using retained settings. Use clean supported x64/ARM machines; establish minimum Windows version and CPU/RAM requirements. Test the final distributable and record its hash in the test report.

## Recommended order

1. Fix and test bounded capture shutdown plus all-track cleanup (R1–R2).
2. Add durable session/processing states and export generations, then crash/storage recovery tests (R6).
3. Complete real dual-channel/Bluetooth acceptance and long-session performance characterization (R3–R4).
4. Correct boundary labels and measure transcription/diarization quality on approved recordings (R5).
5. Gate the signed or Store release on install/update/uninstall tests tied to its exact artifact (R7).

The UI redesign can proceed independently. Recheck any `app.py` findings against its finalized version when importing it; this review does not authorize modifying the shared UI baseline.

## Reproduction artifacts

- Scratch script: `work/production/reliability/probe_faults.py`.
- Scratch results: `work/production/reliability/probe-results.json`.
- Synthetic probe scripts/results are retained in the local production audit evidence outside Git; no personal meeting data is included in this repository.- These are audit probes, not a new automated production test suite. They import only `Recorder` and pure transcript helpers; no `Recorder.start()` or audio enumeration runs.
- Existing test command: with `PYTHONDONTWRITEBYTECODE=1`, run the baseline virtual environment Python with `-m unittest discover -s tests -v` from `outputs/MeetingScribe`.

## Reviewed source fingerprints

SHA-256 values were checked after inspection and again after the probes. The active UI fork may change files later; line references above apply to these versions. Root: `outputs/MeetingScribe`.

| File | SHA-256 |
|---|---|
| `capture.py` | `6F5A003C18E5A7DB7E0054184D375A04C954DB4637015C8C5DE1572633FCB486` |
| `core.py` | `1490A282D9B31009D59D31CF96DA0281DEE885D6F7BD7BC1D33F2B5A44407382` |
| `diagnostics.py` | `3FEFC311E2FBD4AFF370B555BF1713B3BF1847AF7EEB56C92C65C619DD6221AB` |
| `tests/test_core.py` | `FD65623067647E76B57C88939DF9B993C517EB1E28E0C82C2D0EF11C8B9FFCFC` |
| `README.md` | `F98DE30D94020E264DF50E77A0A93DE6ABEE95678E90D2D9F913FEE78A05F3E4` |
| `VALIDATION.md` | `19A5BAB350C030CD4E8E0A2179776E7F27B2804262DC12278A88705CB3B75173` |
| `app.py` | `1836A302B0BA46F15BB4088929935C7D5874B09A20046CFE298D552617BEBC89` |
| `packaging/installer.nsi` | `B0F27A5DC174BD4C7361EDB3C069EC75489606094C6AE8C19DD07EC3F1FDC104` |
| `packaging/MeetingScribe.spec` | `B84EF9D180BCD0B2A0E545129F8572F8A8DCDC83D520E86665AF159A6FD9E51A` |
