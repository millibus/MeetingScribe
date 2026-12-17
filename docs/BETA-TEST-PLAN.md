# Beta acceptance plan

Draft plan, September 16, 2026. These are proposed tests, not claims that they have passed. Capture tests require an explicitly started, consented test session. Never use a real business meeting as the first hardware test.

## Evidence format

For each result record: test ID/date, app source revision or snapshot hash, installer/app SHA-256, Windows build, CPU/architecture/RAM, device make/model/driver and sample format, audio routing, duration, procedure, observed result, logs without meeting content, and issue IDs. For deterministic synthetic fixtures, record generator/version and fixture hashes. Do not attach personal audio or transcripts to automatic reports.

The prior reports prove a useful baseline but do not identify an executable hash. Newly passing tests apply only to the exact tested build; changed capture/packaging code requires relevant checks again.

## Minimum proposed hardware matrix

| Configuration | Required before supported-platform claim |
|---|---|
| Windows 11 x64, Intel CPU | Fresh user account, setup, short/60-minute capture, inference and exports |
| Windows 11 x64, AMD CPU | Same flow with a different audio driver family |
| Two distinct Bluetooth headset models | Separate mic/output capture, join-before-selection, profile change, disconnect/reconnect |
| USB headset | Reference capture without Bluetooth profile switching |
| Windows 11 ARM, x64 emulation | Separate evaluation; claim support only after end-to-end acceptance |
| Proposed minimum-spec computer | Record actual memory, processing time, UI response and thermal behavior before setting requirements |

Use only the measured OS versions and devices in beta release notes. A local startup test on one ARM PC is not cross-platform coverage.

## Functional and failure tests

| ID | Procedure | Acceptance condition |
|---|---|---|
| CAP-01 | Short Teams test: user plus two remote voices take distinct turns | Both tracks audible, own track identified as You, remote labels reviewable, timestamps align; no missing turns |
| CAP-02 | 60-minute recording with known simultaneous markers near start/end | No unexplained loss; alignment measured against markers. Proposed drift budget <=250 ms over an hour, subject to early hardware findings |
| CAP-03 | Record to the advertised maximum duration at highest supported format | File sizes stay valid, stop is controlled, final audio preserved; memory and inference complete within published requirements |
| CAP-04 | Disconnect selected headset, change output route, and start Teams before/after selection | Clear device/error status; no silent substitution of a different input; saved audio recoverable; explicit selection for new session |
| CAP-05 | Silence on one/both inputs, then resume | Meters/warning behave correctly; silence retained in timeline; normal silence is not reported as successful captured speech |
| CAP-06 | Inject disk full, permissions error and a live but stalled writer | Shutdown has a documented finite deadline; remaining resources receive cleanup attempts; partial state recorded and no false success |
| CAP-07 | Sleep/resume and forced process termination during a synthetic session | Interrupted session discoverable and recoverable where bytes exist; no promise to recreate unsaved data |
| CAP-08 | Mute in Teams while recorder remains on | App accurately indicates independent microphone capture and explains behavior before recording |
| ASR-01 | Use permission-cleared reference meetings with diverse voices, quiet/noisy audio and overlap | Word error rate and diarization error measured, including false speech during silence; no blanket accuracy claim |
| ASR-02 | A word crosses consecutive speaker turns without actual overlap | Boundary uncertainty is not misrepresented as simultaneous speakers |
| ASR-03 | 5-, 60- and 180-minute fixtures on minimum and typical hardware | End-to-end elapsed time and peak private memory recorded; advertised duration fits defined memory/time budgets |
| ASR-04 | Cancel processing and retry | Raw audio retained; old transcript/edits remain intact until successful replacement is accepted |
| DATA-01 | Locked Word file, interrupted save, Unicode path/title and read-only destination | Canonical transcript preserved; accurate per-format export status; recover/retry without transcription loss |
| DATA-02 | Open malformed or unsupported-version meeting/transcript files | Friendly bounded validation error; no arbitrary writes or processing paths from manifest content |
| DATA-03 | Two instances target one meeting folder | One writer owns the session; no mixed recordings or lost corrections |
| PRIV-01 | Run inference under an OS-level deny-network policy in a disposable environment | Recording/transcription/export still work; optional activation/update behavior documented separately |
| PRIV-02 | Choose local, OneDrive-synced and removable destinations | User sees selected destination and relevant behavior; no claim that the app controls external sync |
| PKG-01 | Install on a clean PC without Python, developer tools or downloaded models | App starts and completes capture/inference using only packaged dependencies |
| PKG-02 | Upgrade, failed upgrade/rollback and uninstall in disposable test account | Recordings/settings/edits preserved according to published rules; no broad recursive data deletion |
| UI-01 | Keyboard only, screen reader, high contrast and 125/150/200% scaling | Recording state, source selection, errors and export actions are accessible without clipped controls |
| BUY-01 | Trial, purchase, offline restart, reinstall, refund and expiry during recording | Published license rules match behavior; recording is not stopped by expiry; existing user files remain accessible |

## Quality measurement

Start with at least 10 short permission-cleared reference sessions (approximately 100 minutes total) covering clean turn-taking, noise, similar voices, short turns and overlap. This small corpus can find defects; it cannot establish population-wide accuracy. Keep a development subset and held-out evaluation subset so tuning does not erase the value of the measurements.

Report word error rate with a documented normalization rule, speaker diarization error with the overlap/scoring policy stated, fraction of empty/hallucinated turns, median and slowest processing time relative to audio duration, peak memory, and recorder drop/error counts. Evaluate speaker grouping separately from name assignment: this app does not know participant names. Choose quality targets after baseline measurement and review examples with testers; no measured accuracy percentage is available yet.

## Beta feedback and go/no-go

Ask testers whether they successfully configured both sources, obtained a usable transcript, understood which audio was captured, could correct speaker names/text, and would pay for the result. Collect version and device information with their permission; raw meeting content is unnecessary for routine feedback.

Before a public paid release, close every recording/data-loss blocker, verify the supported hardware matrix, finish redistribution/privacy review, pass the exact artifact's install/update/license checks, and obtain owner approval of the offer and listing. Do not average away a reproducible data-loss defect with good satisfaction scores.
