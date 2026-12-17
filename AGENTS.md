# MeetingScribe working rules

- Read README.md, CONTRIBUTING.md and the relevant roadmap section before changing code.
- Work in the checkout assigned to your task. Inspect Git status and preserve other work.
- Keep app recording/transcription local. Do not add cloud APIs, telemetry, purchases or external messaging without the user's instruction.
- Do not open real microphone or loopback recording streams as a test. Use synthetic fixtures/mocks unless a live capture test is explicitly authorized.
- Never track recordings, transcripts, personal settings, credentials, environments, model weights or generated binaries. Run tools/check_repository.py before committing.
- Keep changes focused; run meaningful tests for changed behavior. Report what remains unverified.
- Use feature/fix branches and reviewed PRs into main. The Signal UI requires visual acceptance before merge. Main is not yet a production release.
- Building or publishing an installer is separate from committing source. Follow the release gates in docs/ROADMAP.md; do not invent a license clearance or claim hardware tests passed.
- Preserve raw audio and user edits on failure/retry. Error states must not report success.
