# Live transcription preview

Enable **Live draft** before starting a meeting. Select the microphone and the same playback device used by Teams. The draft appears below the controls in short batches; it is not instant word-by-word dictation. Select **Finish & transcribe** to run the full recording through speaker separation and the higher-quality final transcription, then review/export Word and text.

Clear remote voices get provisional **Speaker 1**, **Speaker 2**, etc. labels. A speaker name panel beside the live draft adds a field for each detected voice and for **You**. Type or correct a name while recording; visible text updates immediately and names save locally after a short typing pause. Clearing a field restores its generic label. Fields remain in place as more voices appear so new results do not disrupt typing. A scrollbar accommodates longer lists.

The worker compares local voice embeddings within this meeting only. Short, overlapping or ambiguous speech remains **Meeting audio** rather than forcing an identity. Leave **Other speakers** on Automatic unless you want to supply a count for the final pass. Live matching does not take participant identities from Teams and does not use that count to force matches.

The final pass can assign different speaker numbers. It uses saved timestamps of clear live voice samples to transfer your names onto the final voice groups, then applies those names to all matching turns and Word/text exports. Conflicting names or ambiguous samples retain generic final labels with review warnings; original live names remain in the meeting and transcript JSON. Rename speaker remains available after processing. This is assistance for review, not a guarantee of speaker identity.

The worker reads eight-second windows with context from the saved WAV files, using the existing local Whisper model with two CPU threads and bundled speaker models with one thread each. If it falls too far behind, it skips ahead in the preview and displays a notice. The full audio remains available for final processing. Speaker-model failure falls back to source labels; preview failure leaves recording running. The final pass stops the preview worker first. Closing the parent causes an orphan worker to exit after its heartbeat expires.

Draft text and scratch files stay in the meeting folder. Draft text is separate from the final transcript; it may differ and is not included as a canonical export. The UI retains at most 200 draft rows. A saved JSONL draft history can grow with the recording. Voice matching is bounded to 30 remote voice groups and 16 time ranges per group. Embeddings stay in worker memory and disappear when it exits; names live in `meeting.json` and sample times in `.live/speakers.json`. No cross-meeting voice profiles are created.

## Validation and limitations

Use the [synthetic test instructions](TESTING.md) to verify the live worker and speaker-name transfer.

Live preview adds CPU/memory use. Names appear after a voice has enough speech to be detected, not instantly when someone joins Teams. Similar voices, noise and changed microphone conditions may split one person into multiple labels or merge people; enter the same name for duplicate labels and review the final transcript. Real Bluetooth capture under simultaneous inference, diverse real voices and long meetings remain hardware acceptance tests. No accuracy percentage has been established.
