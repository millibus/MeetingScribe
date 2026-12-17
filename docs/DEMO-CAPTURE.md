# Synthetic screenshots and walkthrough plan

Owner: maintainer/review team. This is our capture work, not a request for testers to supply private screenshots. Status on October 2, 2026: no new product screenshot or walkthrough captured. The active host is macOS; an authorized Windows execution/capture session is not attached to this task. Windows access and exact-build launch must be verified before capture. A Mac Tk adapter or mockup cannot establish the Windows product experience.

## Capture setup

Use a disposable Windows account and isolated synthetic meeting directory with no personal files. Record the Windows version/architecture, application version, source/build identity and installer SHA-256 privately. Use the approved exact installer or a committed source build, and label which one. Do not publish desktop account names or private paths. Disable notifications, use generic device labels, clear recent-file history in the disposable account, and close unrelated apps.

For transcript/library screenshots, use a synthetic fixture derived from `tests/test_ui.py`: meeting title `Product review`, participants `You`, `Speaker 1`, `Speaker 2`, and the fictional pilot discussion. Clearly label the demonstration as synthetic. Fixture loading should be done only in the disposable demo directory, never overwrite an existing meeting folder or settings file. If a fixture needs code, review it separately before use.

Do not open real recording streams as part of this capture plan. A live audio demonstration requires separate explicit authorization and participant consent. Do not animate meters or fake a successful recording/transcription state.

## Shot list and walkthrough

| Shot | Genuine action | Caption / assertion |
|---|---|---|
| Capture setup | Open installed app, show input/output selection with generic labels | Windows preview; microphone and playback are separate sources |
| Library | Open isolated synthetic meeting | Local saved meetings; synthetic content |
| Transcript | Review fixture, correct a speaker label | Labels are editable; automatic labels may need correction |
| Export | Save Word/text to disposable local folder, inspect content | Manual export; later upload to an AI assistant is separate |
| Settings | Show save-location/live-preview controls | Local files are not app-encrypted; synced folders can share them |

A short walkthrough should introduce the Windows preview, open the synthetic meeting, correct a label, export, and finish with known limits and privacy behavior. Caption every meaningful action; include no claim that synthetic data demonstrates real meeting accuracy. Do not use marketing language promising complete privacy or production support.

## Media acceptance

Inspect every frame at full size for personal paths, contact information, notifications, accounts, real meeting names and metadata. Crop to the application when useful; keep controls legible. Remove metadata from the final media using an approved local tool, then re-inspect the exported file. Add descriptive alt text and capture date/build identity. Store only the reviewed final media in a presentation allowlist; keep raw captures private. Obtain owner approval of exact media and publication destination before uploading.
