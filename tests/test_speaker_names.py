import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from core import export_transcript, save_json
from live_speakers import VoiceBank, word_speaker, UNKNOWN
from live_transcription import draft_rows
from speaker_notes import final_names


class SpeakerNameTests(unittest.TestCase):
    def test_voice_ids_survive_later_chunks_and_ambiguous_samples_stay_unknown(self):
        bank = VoiceBank()
        self.assertEqual(bank.identify([1., 0., 0.]), 'live:1')
        self.assertEqual(bank.identify([0., 1., 0.]), 'live:2')
        self.assertEqual(bank.identify([.98, .1, 0.]), 'live:1')
        self.assertEqual(bank.identify([1., 1., 0.]), UNKNOWN)
        self.assertEqual(bank.identify([float('nan'), 1., 0.]), UNKNOWN)
        self.assertEqual(len(bank.voices), 2)
        self.assertEqual(VoiceBank(limit=0).identify([1.]), UNKNOWN)

    def test_short_overlapping_samples_are_not_saved_and_memory_is_bounded(self):
        bank = VoiceBank()
        key = bank.identify([1., 0.])
        bank.remember(key, 0, .5)
        bank.remember(key, 1, 3)
        bank.remember(key, 2, 4)
        for start in range(10, 100, 3):
            bank.remember(key, start, start+2)
        self.assertEqual(len(bank.samples[key]), 16)
        self.assertEqual(bank.samples[key][0], {'start': 1, 'end': 3})
        self.assertNotIn('embedding', json.dumps(bank.snapshot()))

    def test_words_split_when_speaker_changes_and_overlap_is_unknown(self):
        turns = [{'start': 0, 'end': 2, 'speaker': 'live:1'},
                 {'start': 2, 'end': 4, 'speaker': 'live:2'}]
        words = [SimpleNamespace(start=.2, end=1, word='First'),
                 SimpleNamespace(start=2.2, end=3, word='Second')]
        rows = draft_rows([SimpleNamespace(words=words)], 'meeting', 0, 0, 8, turns)
        self.assertEqual([row['speaker'] for row in rows], ['live:1', 'live:2'])
        self.assertEqual(word_speaker(1.5, 2, turns + [{'start': 1, 'end': 3, 'speaker': 'live:3'}]), UNKNOWN)

    def test_names_transfer_by_time_even_when_final_numbers_change_and_export(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            save_json(folder / '.live' / 'speakers.json', {
                'live:1': [{'start': 5, 'end': 8}], 'live:2': [{'start': 12, 'end': 15}]})
            turns = [{'start': 4, 'end': 9, 'speaker': 'Speaker 2'},
                     {'start': 11, 'end': 16, 'speaker': 'Speaker 1'}]
            names, warnings = final_names(folder, {'live:1': 'Zoë', 'live:2': 'Alex', 'You': 'Martin'}, turns)
            self.assertEqual(names, {'Speaker 2': 'Zoë', 'Speaker 1': 'Alex', 'You': 'Martin'})
            self.assertFalse(warnings)
            path, _ = export_transcript(folder, {'title': 'Synthetic', 'names': names, 'rows': [
                {'start': 5, 'end': 7, 'speaker': 'Speaker 2', 'text': 'Synthetic turn'}]})
            self.assertIn('Zoë: Synthetic turn', path.read_text(encoding='utf-8-sig'))

    def test_conflicting_names_overlap_and_missing_samples_do_not_guess(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            save_json(folder / '.live' / 'speakers.json', {
                'live:1': [{'start': 1, 'end': 3}], 'live:2': [{'start': 4, 'end': 6}],
                'live:3': [{'start': 8, 'end': 10}]})
            turns = [{'start': 0, 'end': 7, 'speaker': 'Speaker 1'},
                     {'start': 8, 'end': 11, 'speaker': 'Speaker 2'},
                     {'start': 9, 'end': 12, 'speaker': 'Speaker 3'}]
            names, warnings = final_names(folder, {'live:1': 'Alex', 'live:2': 'Sam', 'live:3': 'Lee', 'live:4': 'Jo'}, turns)
            self.assertFalse(names)
            self.assertIn('conflicting', ' '.join(warnings))
            self.assertIn('Jo', ' '.join(warnings))
            self.assertIn('Saved live names', ' '.join(warnings))
            (folder / '.live' / 'speakers.json').write_text('broken')
            names, warnings = final_names(folder, {'live:1': 'Alex', 'You': 'Martin'}, turns)
            self.assertEqual(names, {'You': 'Martin'})
            self.assertTrue(warnings)


if __name__ == '__main__':
    unittest.main()
