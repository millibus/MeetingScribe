# Current status

MeetingScribe 1.3.0 prepares an MIT-licensed source release and an unsigned Windows x64 installer. The current source is available under [MIT + No Claude (see LICENSE.txt)](../LICENSE.txt). See the [changelog](../CHANGELOG.md) for reliability, UI, setup and update changes.

Recording, local English transcription, speaker-name editing, and Word/text export are in scope. Source setup downloads pinned speech models. The installer recipe uses verified model downloads at build time and packages the resulting files with the application. The Microsoft runtime prerequisite is obtained separately from Microsoft by installer setup if needed.

Synthetic tests, exact installer review, clean-Windows install/update/uninstall, real-device testing, and third-party redistribution review are separate checks. See the [roadmap](ROADMAP.md), [test instructions](TESTING.md), and [public launch checklist](PUBLIC-LAUNCH.md).
