import contextlib
import errno
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
import wave
import zipfile
import core
from core import (assign_speaker, group_words, timestamp, export_transcript, transcript_paths,
                  count_words, reading_minutes, transcript_markdown, discard_meeting, save_json,
                  process_meeting)
from capture import TimelineWriter


@contextlib.contextmanager
def _patch_module(name, module):
    sentinel = object()
    previous = sys.modules.get(name, sentinel)
    sys.modules[name] = module
    try:
        yield
    finally:
        if previous is sentinel:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous


def _write_pcm_wav(path, frames=1600, amplitude=8000, rate=16000, channels=1):
    sample = struct.pack('<h', amplitude) * channels
    with wave.open(str(path), 'wb') as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(sample * frames)


class TranscriptTests(unittest.TestCase):
    def test_export_filename_is_safe_and_keeps_meeting_title(self):
        with tempfile.TemporaryDirectory() as folder:
            text, word = transcript_paths(folder, 'Cowork Daily - 9.17.26')
            self.assertEqual(word.name, 'Cowork Daily - 9.17.26 TRANSCRIPT.docx')
            self.assertEqual(text.name, 'Cowork Daily - 9.17.26 TRANSCRIPT.txt')
            for title in ['../../A:B?*|<>', 'CON', '', ' . ', '😀' * 400]:
                with self.subTest(title=title[:25]):
                    text, word = transcript_paths(folder, title)
                    self.assertEqual(word.parent, Path(folder))
                    self.assertNotRegex(word.name, r'[<>:"/\\|?*\x00-\x1f]')
                    self.assertLessEqual(len(str(word.with_suffix('.tmp.docx')).encode('utf-16-le')) // 2, 240)

    def test_named_export_preserves_previous_exports_and_stable_json(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / 'transcript.txt'
            original.write_text('Previous export')
            export_transcript(folder, {'title': 'First title', 'rows': []})
            export_transcript(folder, {'title': 'Revised title', 'rows': []})
            self.assertEqual(original.read_text(), 'Previous export')
            self.assertTrue((Path(folder) / 'First title TRANSCRIPT.docx').exists())
            self.assertTrue((Path(folder) / 'Revised title TRANSCRIPT.docx').exists())
            self.assertEqual(json.loads((Path(folder) / 'transcript.json').read_text())['title'], 'Revised title')

    def test_save_json_retries_transient_permission_error_and_uses_unique_temp(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'settings.json'
            real_replace = Path.replace
            seen_temps = []
            attempts = {'count': 0}

            def flaky_replace(self_path, dst):
                seen_temps.append(self_path.name)
                attempts['count'] += 1
                if attempts['count'] < 3:
                    raise PermissionError('Transient lock')
                return real_replace(self_path, dst)

            with patch.object(Path, 'replace', flaky_replace), patch.object(core.time, 'sleep'):
                save_json(target, {'saved': True})

            self.assertEqual(attempts['count'], 3)
            self.assertNotEqual(seen_temps[0], 'settings.json.tmp')
            self.assertTrue(seen_temps[0].startswith('settings.json.'))
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), {'saved': True})
            self.assertEqual(list(Path(folder).glob('*.tmp')), [])

    def test_save_json_cleans_up_temp_file_on_permanent_replace_error(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'meeting.json'
            target.write_text('{"keep": 1}', encoding='utf-8')
            with patch.object(Path, 'replace', side_effect=PermissionError('Locked')), \
                 patch.object(core.time, 'sleep'):
                with self.assertRaises(PermissionError):
                    save_json(target, {'keep': 2})
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), {'keep': 1})
            self.assertEqual(list(Path(folder).glob('*.tmp')), [])

    def test_speaker_assignment_keeps_uncertainty_and_overlap(self):
        turns = [{'start': 0, 'end': 2, 'speaker': 'Speaker 1'},
                 {'start': 1.5, 'end': 4, 'speaker': 'Speaker 2'}]
        self.assertEqual(assign_speaker(.3, .8, turns), 'Speaker 1')
        self.assertEqual(assign_speaker(2.1, 2.4, turns), 'Speaker 2')
        self.assertEqual(assign_speaker(1.6, 1.9, turns), 'Overlapping speakers')
        self.assertEqual(assign_speaker(10, 11, turns), 'Uncertain speaker')

    def test_speaker_assignment_distinguishes_sequential_boundaries_from_overlap(self):
        sequential = [{'start': 0.0, 'end': 5.0, 'speaker': 'Speaker 1'},
                      {'start': 5.0, 'end': 10.0, 'speaker': 'Speaker 2'}]
        self.assertEqual(assign_speaker(4.95, 5.15, sequential), 'Speaker 2')
        self.assertEqual(assign_speaker(4.85, 5.05, sequential), 'Speaker 1')
        self.assertEqual(assign_speaker(4.90, 5.10, sequential), 'Speaker 1')

        gapped = [{'start': 0.0, 'end': 4.9, 'speaker': 'Speaker 1'},
                  {'start': 5.1, 'end': 10.0, 'speaker': 'Speaker 2'}]
        self.assertEqual(assign_speaker(4.8, 5.3, gapped), 'Speaker 2')

        tiny_overlap = [{'start': 0.0, 'end': 5.02, 'speaker': 'Speaker 1'},
                        {'start': 5.0, 'end': 10.0, 'speaker': 'Speaker 2'}]
        self.assertEqual(assign_speaker(4.90, 5.10, tiny_overlap), 'Speaker 1')

        same_speaker = [{'start': 0.0, 'end': 2.0, 'speaker': 'Speaker 1'},
                        {'start': 1.0, 'end': 3.0, 'speaker': 'Speaker 1'}]
        self.assertEqual(assign_speaker(1.2, 1.8, same_speaker), 'Speaker 1')

        self.assertEqual(assign_speaker(5.0, 5.0, sequential), 'Uncertain speaker')

    def test_interleaved_sources_keep_chronological_order(self):
        words = [{'start': 3, 'end': 4, 'speaker': 'You', 'text': 'yes'},
                 {'start': 0, 'end': 1, 'speaker': 'Speaker 1', 'text': ' Hello'},
                 {'start': 1.1, 'end': 1.4, 'speaker': 'Speaker 1', 'text': ' there.'},
                 {'start': 5, 'end': 6, 'speaker': 'Speaker 1', 'text': 'next'}]
        rows = group_words(words)
        self.assertEqual([x['speaker'] for x in rows], ['Speaker 1', 'You', 'Speaker 1'])
        self.assertEqual(rows[0]['text'], 'Hello there.')

    def test_word_text_and_json_have_renamed_speakers_unicode_and_warnings(self):
        transcript = {'title': 'Budget & review', 'created': '2026-09-16',
                      'names': {'Speaker 1': 'Zoë'}, 'warnings': ['Audio gap detected.'],
                      'rows': [{'start': 3661, 'end': 3663, 'speaker': 'Speaker 1', 'text': 'Café <plan> approved.'}]}
        with tempfile.TemporaryDirectory() as temp:
            export_transcript(temp, transcript)
            path = Path(temp)
            text = (path / 'Budget & review TRANSCRIPT.txt').read_text(encoding='utf-8-sig')
            self.assertIn('[01:01:01] Zoë: Café <plan> approved.', text)
            self.assertIn('Audio gap detected.', text)
            self.assertEqual(json.loads((path / 'transcript.json').read_text(encoding='utf-8')), transcript)
            with zipfile.ZipFile(path / 'Budget & review TRANSCRIPT.docx') as doc:
                xml = doc.read('word/document.xml').decode()
                self.assertIn('Zoë', xml)
                self.assertIn('Café &lt;plan&gt; approved.', xml)

    def test_export_transcript_strips_xml_control_chars_for_docx(self):
        transcript = {
            'title': 'Budget\x00\x0b review\x1f',
            'created': '2026-09-16\x0c',
            'names': {'Speaker 1': 'Zoë\x07'},
            'warnings': ['Warning\x01 note\x08.'],
            'rows': [{'start': 5, 'end': 7, 'speaker': 'Speaker 1', 'text': 'Agenda\x00\x0b\x1e item\t1\ufffe'}],
        }
        with tempfile.TemporaryDirectory() as temp:
            _, word_path = export_transcript(temp, transcript)
            with zipfile.ZipFile(word_path) as doc:
                xml = doc.read('word/document.xml').decode('utf-8')
            self.assertIn('Budget review', xml)
            self.assertIn('2026-09-16', xml)
            self.assertIn('Warning note.', xml)
            self.assertIn('Zoë', xml)
            self.assertIn('<w:t>Agenda item</w:t><w:tab/><w:t>1</w:t>', xml)
            self.assertNotRegex(xml, r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')
            self.assertEqual(json.loads((Path(temp) / 'transcript.json').read_text(encoding='utf-8')), transcript)

    def test_export_transcript_cleans_up_temp_files_when_replace_fails(self):
        transcript = {'title': 'Locked Export', 'created': '2026-09-16', 'rows': [
            {'start': 0, 'end': 1, 'speaker': 'You', 'text': 'Hello.'},
        ]}
        real_replace = Path.replace

        for locked_suffix in ('.docx', '.txt'):
            with self.subTest(locked_suffix=locked_suffix), tempfile.TemporaryDirectory() as temp:
                def fail_locked(self_path, dst):
                    if Path(dst).suffix == locked_suffix:
                        raise PermissionError('File open in another app')
                    return real_replace(self_path, dst)

                with patch.object(Path, 'replace', fail_locked), patch.object(core.time, 'sleep'):
                    with self.assertRaises(PermissionError):
                        export_transcript(temp, transcript)
                folder = Path(temp)
                self.assertTrue((folder / 'transcript.json').exists())
                leftovers = [p.name for p in folder.iterdir() if '.tmp.' in p.name or p.name.endswith('.tmp')]
                self.assertEqual(leftovers, [])

    def test_word_count_and_reading_time(self):
        transcript = {'rows': [{'text': 'one two three'}, {'text': ' four  '}]}
        self.assertEqual(count_words(transcript), 4)
        self.assertEqual(reading_minutes(transcript), 1)
        self.assertEqual(reading_minutes({'rows': []}), 1)
        self.assertEqual(reading_minutes({'rows': [{'text': 'w ' * 401}]}), 3)

    def test_markdown_uses_display_names_and_keeps_raw_labels(self):
        transcript = {'title': 'Review', 'created': '2026-09-16T09:00:00-07:00',
                      'names': {'Speaker 1': 'Ana'}, 'warnings': ['Check overlap.'],
                      'rows': [{'start': 3, 'speaker': 'Speaker 1', 'text': 'Ready.'},
                               {'start': 65, 'speaker': 'Speaker 2', 'text': 'Café dates?'}]}
        self.assertEqual(transcript_markdown(transcript),
                         '# Review\n\n2026-09-16T09:00:00-07:00\n\n'
                         '> Generated locally. Speaker labels and wording may need correction.\n'
                         '> Check overlap.\n\n'
                         '**[00:00:03] Ana:** Ready.\n\n'
                         '**[00:01:05] Speaker 2:** Café dates?\n')

    def test_markdown_keeps_literal_syntax_visible(self):
        transcript = {'title': 'Q3 #1 <draft>', 'names': {'Speaker 1': 'Ana_B'},
                      'rows': [{'start': 0, 'speaker': 'Speaker 1',
                                'text': r'Replace <customer> with *all* [links] and C:\temp.'}]}
        markdown = transcript_markdown(transcript)
        self.assertTrue(markdown.startswith('# Q3 \\#1 \\<draft\\>\n'))
        self.assertIn('**[00:00:00] Ana\\_B:** Replace \\<customer\\> with \\*all\\* \\[links\\] and C:\\\\temp.\n',
                      markdown)

    def test_discard_moves_folder_and_refuses_collision(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            meeting = root / 'm1'
            meeting.mkdir()
            (meeting / 'meeting.json').write_text('{}')
            moved = discard_meeting(meeting, root)
            self.assertEqual(moved, root / 'Discarded' / 'm1')
            self.assertTrue((moved / 'meeting.json').exists())
            self.assertFalse(meeting.exists())
            meeting.mkdir()
            with self.assertRaises(FileExistsError):
                discard_meeting(meeting, root)
            self.assertTrue(meeting.exists())

    def test_discard_falls_back_to_shutil_move_on_exdev_and_reraises_other_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            meeting = root / 'm_cross'
            meeting.mkdir()
            (meeting / 'meeting.json').write_text('{"title": "Move me"}', encoding='utf-8')
            with patch.object(Path, 'rename', side_effect=OSError(errno.EXDEV, 'Cross-device link')):
                moved = discard_meeting(meeting, root)
            self.assertEqual(moved, root / 'Discarded' / 'm_cross')
            self.assertTrue((moved / 'meeting.json').exists())
            self.assertFalse(meeting.exists())

            locked = root / 'm_locked'
            locked.mkdir()
            with patch.object(Path, 'rename', side_effect=PermissionError('Access denied')), \
                 patch.object(core.shutil, 'move') as move_mock:
                with self.assertRaises(PermissionError):
                    discard_meeting(locked, root)
            move_mock.assert_not_called()

    def test_process_meeting_validates_manifest_before_loading_models(self):
        invalid_manifests = [
            [],
            {},
            {'title': 'Missing created'},
            {'created': '2026-09-16'},
            {'title': '   ', 'created': '2026-09-16'},
            {'title': 'Bad warnings', 'created': '2026-09-16', 'warnings': 'not-a-list'},
            {'title': 'Bad names', 'created': '2026-09-16', 'live_names': ['not-a-dict']},
        ]
        for payload in invalid_manifests:
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                (folder / 'meeting.json').write_text(json.dumps(payload), encoding='utf-8')
                with patch.object(core, 'models_ready', return_value=True), \
                     patch('local_whisper.whisper_model', side_effect=AssertionError('Model should not load')):
                    with self.assertRaises(ValueError):
                        process_meeting(folder, 0, lambda _: None)

    def _fake_inference_modules(self, turns=None, words_by_call=None):
        turns = list(turns or [])
        words_by_call = list(words_by_call or [[SimpleNamespace(start=0.1, end=0.4, word=' hello')]])

        class FakeTurns(list):
            def sort_by_start_time(self):
                return sorted(self, key=lambda item: item.start)

        class FakeConfig:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def validate(self):
                return True

        class FakeDiarizer:
            def __init__(self, cfg):
                self.cfg = cfg

            def process(self, samples, callback=None):
                if callback:
                    callback(1, 1)
                return FakeTurns(turns)

        fake_so = ModuleType('sherpa_onnx')
        fake_so.OfflineSpeakerDiarizationConfig = FakeConfig
        fake_so.OfflineSpeakerSegmentationModelConfig = FakeConfig
        fake_so.OfflineSpeakerSegmentationPyannoteModelConfig = FakeConfig
        fake_so.SpeakerEmbeddingExtractorConfig = FakeConfig
        fake_so.FastClusteringConfig = FakeConfig
        fake_so.OfflineSpeakerDiarization = FakeDiarizer

        call_index = {'i': 0}

        class FakeWhisperModel:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, samples, **kwargs):
                idx = call_index['i']
                call_index['i'] += 1
                words = words_by_call[idx] if idx < len(words_by_call) else []
                return [SimpleNamespace(end=0.5, words=words)], None

        return fake_so, FakeWhisperModel

    def test_process_meeting_transcribes_intact_track_when_other_track_fails_decode(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            save_json(folder / 'meeting.json', {'title': 'Partial Recovery', 'created': '2026-09-16'})
            (folder / 'meeting.wav').write_bytes(b'not-a-valid-wav')
            _write_pcm_wav(folder / 'microphone.wav', frames=8000, amplitude=6000)

            fake_so, FakeWhisperModel = self._fake_inference_modules(
                words_by_call=[[SimpleNamespace(start=0.1, end=0.4, word=' Ready')]],
            )
            with patch.object(core, 'models_ready', return_value=True), \
                 _patch_module('sherpa_onnx', fake_so), \
                 patch('local_whisper.whisper_model', return_value=FakeWhisperModel):
                transcript = process_meeting(folder, 0, lambda _: None)

            self.assertEqual(len(transcript['rows']), 1)
            self.assertEqual(transcript['rows'][0]['speaker'], 'You')
            self.assertEqual(transcript['rows'][0]['text'], 'Ready')
            self.assertTrue(any('meeting' in w.lower() for w in transcript['warnings']))
            self.assertEqual((folder / 'meeting.wav').read_bytes(), b'not-a-valid-wav')
            self.assertTrue((folder / 'Partial Recovery TRANSCRIPT.docx').exists())
            self.assertTrue(transcript['partial_recovery'])
            self.assertTrue(json.loads((folder / 'transcript.json').read_text())['partial_recovery'])

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            save_json(folder / 'meeting.json', {'title': 'Meeting Intact', 'created': '2026-09-16'})
            _write_pcm_wav(folder / 'meeting.wav', frames=8000, amplitude=6000)
            (folder / 'microphone.wav').write_bytes(b'corrupt-mic')

            fake_so, FakeWhisperModel = self._fake_inference_modules(
                turns=[SimpleNamespace(start=0.0, end=1.0, speaker=0)],
                words_by_call=[[SimpleNamespace(start=0.1, end=0.4, word=' Remote')]],
            )
            with patch.object(core, 'models_ready', return_value=True), \
                 _patch_module('sherpa_onnx', fake_so), \
                 patch('local_whisper.whisper_model', return_value=FakeWhisperModel):
                transcript = process_meeting(folder, 0, lambda _: None)

            self.assertEqual(len(transcript['rows']), 1)
            self.assertEqual(transcript['rows'][0]['speaker'], 'Speaker 1')
            self.assertEqual(transcript['rows'][0]['text'], 'Remote')
            self.assertTrue(any('microphone' in w.lower() for w in transcript['warnings']))
            self.assertEqual((folder / 'microphone.wav').read_bytes(), b'corrupt-mic')

    def test_partial_recovery_without_recognized_speech_writes_no_transcript(self):
        for words in ([], [SimpleNamespace(start=0.1, end=0.4, word=' ')]):
            with self.subTest(words=words), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                save_json(folder / 'meeting.json', {'title': 'No speech', 'created': '2026-09-16'})
                (folder / 'meeting.wav').write_bytes(b'broken')
                _write_pcm_wav(folder / 'microphone.wav', amplitude=100)
                before = {p.name: p.read_bytes() for p in folder.iterdir()}
                fake_so, model = self._fake_inference_modules(words_by_call=[words])
                with patch.object(core, 'models_ready', return_value=True), \
                     _patch_module('sherpa_onnx', fake_so), \
                     patch('local_whisper.whisper_model', return_value=model):
                    with self.assertRaisesRegex(RuntimeError, 'Could not process recorded audio'):
                        process_meeting(folder, 0, lambda _: None)
                self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)

    def test_partial_retry_preserves_edited_transcript_and_exports(self):
        for failure in ('corrupt', 'missing', 'empty'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                manifest = {'title': 'Edited', 'created': '2026-09-16'}
                save_json(folder / 'meeting.json', manifest)
                if failure == 'corrupt':
                    (folder / 'meeting.wav').write_bytes(b'broken')
                elif failure == 'empty':
                    _write_pcm_wav(folder / 'meeting.wav', amplitude=0)
                _write_pcm_wav(folder / 'microphone.wav', amplitude=0 if failure == 'empty' else 6000)
                prior = dict(manifest, names={'Speaker 1': 'Taylor'},
                             rows=[{'start': 0, 'end': 1, 'speaker': 'Speaker 1', 'text': 'Corrected'}])
                paths = (folder / 'transcript.json', *export_transcript(folder, prior),
                         folder / 'microphone.wav', folder / 'meeting.wav')
                before = {path: path.read_bytes() for path in paths if path.exists()}
                fake_so, model = self._fake_inference_modules()
                with patch.object(core, 'models_ready', return_value=True), \
                     _patch_module('sherpa_onnx', fake_so), \
                     patch('local_whisper.whisper_model', return_value=model):
                    with self.assertRaisesRegex(RuntimeError, 'existing transcript'):
                        process_meeting(folder, 0, lambda _: None)
                self.assertEqual({path: path.read_bytes() for path in paths if path.exists()}, before)

    def test_process_meeting_fails_cleanly_when_all_present_tracks_fail_and_preserves_edits(self):
        for include_mic in (True, False):
            with self.subTest(include_mic=include_mic), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                save_json(folder / 'meeting.json', {'title': 'Broken Audio', 'created': '2026-09-16'})
                prior = {'title': 'Broken Audio', 'created': '2026-09-16',
                         'rows': [{'start': 0, 'end': 1, 'speaker': 'You', 'text': 'Prior edit'}]}
                save_json(folder / 'transcript.json', prior)
                (folder / 'meeting.wav').write_bytes(b'corrupt-meeting')
                if include_mic:
                    (folder / 'microphone.wav').write_bytes(b'corrupt-mic')

                fake_so, FakeWhisperModel = self._fake_inference_modules()
                with patch.object(core, 'models_ready', return_value=True), \
                     _patch_module('sherpa_onnx', fake_so), \
                     patch('local_whisper.whisper_model', return_value=FakeWhisperModel):
                    with self.assertRaisesRegex(RuntimeError, 'Could not process recorded audio'):
                        process_meeting(folder, 0, lambda _: None)

                self.assertEqual((folder / 'meeting.wav').read_bytes(), b'corrupt-meeting')
                self.assertEqual(json.loads((folder / 'transcript.json').read_text(encoding='utf-8')), prior)

    def test_timeline_does_not_compress_silence(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'test.wav'
            writer = TimelineWriter(path, 1000, 1)
            writer.write(1, b'\x01\x00' * 1000)
            writer.write(4, b'\x02\x00' * 1000)
            writer.close(6)
            with wave.open(str(path), 'rb') as audio:
                self.assertEqual(audio.getnframes(), 6000)
                data = audio.readframes(6000)
            self.assertEqual(data[:2000], bytes(2000))
            self.assertEqual(data[2000:4000], b'\x01\x00' * 1000)
            self.assertEqual(data[4000:8000], bytes(4000))
            self.assertEqual(data[8000:10000], b'\x02\x00' * 1000)

    def test_duplicate_audio_does_not_extend_timeline(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'test.wav'
            writer = TimelineWriter(path, 1000, 2)
            writer.write(0, bytes(4000))
            writer.write(.5, bytes(4000))
            writer.close(1.5)
            with wave.open(str(path), 'rb') as audio:
                self.assertEqual(audio.getnframes(), 1500)


if __name__ == '__main__':
    unittest.main()
