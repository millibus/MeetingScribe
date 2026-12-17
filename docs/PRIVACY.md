# MeetingScribe privacy guide

MeetingScribe records the selected microphone and Windows playback output. The microphone records independently of the meeting app’s mute button, and the playback track can include other apps and notifications. Transcription and speaker matching use local models. MeetingScribe does not upload meeting content, send analytics, or submit crash reports automatically.

A meeting folder stores audio, meeting titles, times and device names, transcripts and edits, live draft history, and entered speaker names. Live voice embeddings stay in memory within the meeting. Local error reports can contain paths and stack traces. Inspect and redact any report before sharing it.

Meetings are saved under local application data by default. A synchronized or network folder allows a separate service to handle those files. Sharing an export with an AI assistant sends it to that service. MeetingScribe does not encrypt saved files or delete them on a schedule. Uninstall preserves meetings and settings. To remove them, close the app and delete the relevant files and any independent copies.

Source setup downloads dependencies and models. The GitHub release installer includes the models, and setup downloads a signed Visual C++ prerequisite from Microsoft if necessary. Source updates contact GitHub and may download dependencies or models.
