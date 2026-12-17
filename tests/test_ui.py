"""Safe desktop regressions: synthetic files only; audio capture is always mocked."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch
import zipfile

import app as app_module
from core import save_json, transcript_paths


class SignalUITests(unittest.TestCase):
    def test_retry_waits_for_an_unfinished_disk_writer(self):
        self.load_fixture()
        self.ui.pending_writers = [SimpleNamespace(is_alive=lambda: True)]
        with patch.object(app_module, 'process_meeting') as process:
            self.ui.transcribe()
            process.assert_not_called()
        self.mocks['showwarning'].assert_called_once()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='meetingscribe-ui-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.meetings = self.root / 'Meetings'
        self.meetings.mkdir()
        self.devices = ([{'name': 'Synthetic microphone'}], [{'name': 'Synthetic output'}])
        self.mocks = {}
        for name, options in {
            'DATA_ROOT': {'new': self.root / 'Settings'},
            'default_meetings_folder': {'return_value': self.meetings},
            'get_devices': {'return_value': self.devices},
            'models_ready': {'return_value': True},
            'Recorder': {'side_effect': AssertionError('Audio capture is forbidden in UI tests')},
        }.items():
            mocker = patch.object(app_module, name, **options)
            self.mocks[name] = mocker.start()
            self.addCleanup(mocker.stop)
        for namespace, name in [
            ('messagebox', 'showerror'), ('messagebox', 'showinfo'),
            ('messagebox', 'showwarning'), ('messagebox', 'askyesno'),
            ('messagebox', 'askyesnocancel'),
            ('filedialog', 'askdirectory'), ('filedialog', 'askopenfilename'),
            ('simpledialog', 'askstring'), ('os', 'startfile'),
        ]:
            mocker = patch.object(getattr(app_module, namespace), name, return_value=None,
                                  create=(namespace, name) == ('os', 'startfile'))
            self.mocks[name] = mocker.start()
            self.addCleanup(mocker.stop)
        self.ui = app_module.App()
        self.ui.withdraw()
        self.addCleanup(self.destroy_ui)
        self.cancel_callbacks()
        self.ui.refresh()
        self.ui.update_idletasks()

    def cancel_callbacks(self):
        for callback in self.ui.tk.splitlist(self.ui.tk.call('after', 'info')):
            self.ui.after_cancel(callback)

    def destroy_ui(self):
        self.ui.progress.stop()
        self.cancel_callbacks()
        self.ui.destroy()

    def fixture(self, folder_name='2026-09-16_review'):
        folder = self.meetings / folder_name
        manifest = {'title': 'Product review', 'created': '2026-09-16T09:00:00-07:00',
                    'duration': 95, 'state': 'recorded', 'warnings': []}
        transcript = {
            'title': manifest['title'], 'created': manifest['created'],
            'names': {}, 'warnings': ['Synthetic transcript for UI verification.'],
            'rows': [
                {'start': 0, 'end': 2, 'speaker': 'You', 'text': 'Let us review the plan.'},
                {'start': 3, 'end': 6, 'speaker': 'Speaker 1', 'text': 'The café pilot is ready.'},
                {'start': 7, 'end': 9, 'speaker': 'Speaker 2', 'text': 'I will check the dates.'},
                {'start': 10, 'end': 12, 'speaker': 'Speaker 1', 'text': 'Thank you. I will send it.'},
            ],
        }
        save_json(folder / 'meeting.json', manifest)
        save_json(folder / 'transcript.json', transcript)
        return folder

    def load_fixture(self):
        folder = self.fixture()
        self.ui.load_meeting(folder)
        self.mocks['showerror'].assert_not_called()
        return folder

    def test_header_shows_duration_and_reading_time(self):
        self.load_fixture()
        self.assertEqual(self.ui.transcript_meta.cget('text'),
                         'CONVERSATION  ·  3 SPEAKERS  ·  4 TURNS  ·  00:01:35  ·  1 MIN READ')

    def test_header_excludes_placeholder_speakers_but_preserves_their_turns(self):
        self.load_fixture()
        speakers = ('You', 'Uncertain speaker', 'Overlapping speakers', 'You')
        for row, speaker in zip(self.ui.transcript['rows'], speakers):
            row['speaker'] = speaker
        self.ui.display()

        self.assertIn('1 SPEAKERS  ·  4 TURNS', self.ui.transcript_meta.cget('text'))
        self.assertEqual(len(self.ui.tree.get_children()), len(speakers))
        rendered = self.ui.tree._text.get('1.0', 'end')
        self.assertIn('Uncertain speaker', rendered)
        self.assertIn('Overlapping speakers', rendered)

    def test_copy_markdown_puts_transcript_on_clipboard(self):
        self.load_fixture()
        with patch.object(self.ui, 'clipboard_append') as append:
            self.ui.copy_markdown()
        append.assert_called_once_with(app_module.transcript_markdown(self.ui.transcript))
        self.assertIn('Markdown copied', self.ui.status.get())

    def test_copy_markdown_disabled_without_transcript_or_while_busy(self):
        self.assertEqual(str(self.ui.copy_btn.cget('state')), 'disabled')
        self.load_fixture()
        self.assertEqual(str(self.ui.copy_btn.cget('state')), 'normal')
        self.ui.set_busy(True)
        self.assertEqual(str(self.ui.copy_btn.cget('state')), 'disabled')
        self.ui.set_busy(False)

    def test_duration_notice_only_in_final_five_minutes(self):
        notice = app_module.duration_notice
        self.assertIsNone(notice(3600 - 301, 3600))
        self.assertEqual(notice(3600 - 299.5, 3600),
                         'Recording stops automatically in 00:04:59. Start a new recording afterwards to keep going.')
        self.assertIsNone(notice(3600, 3600))
        self.assertIn('00:03:00', notice(0, 180))

    def test_poll_shows_countdown_over_silence_warning(self):
        self.ui.recorder = SimpleNamespace(
            epoch=app_module.time.monotonic() - 3400, max_duration=3600,
            levels={'microphone': 0, 'meeting': 0},
            last_callback={'microphone': 0, 'meeting': 0},
            last_signal={'microphone': 0, 'meeting': 0}, health=lambda: None)
        self.ui.live_session = None
        self.ui.poll()
        self.cancel_callbacks()
        self.assertTrue(self.ui.signal_status.get().startswith('Recording stops automatically in 00:03:'))
        self.ui.recorder = None

    def test_short_partial_recovery_warns_without_offering_discard(self):
        folder = self.load_fixture()
        partial = dict(self.ui.transcript, rows=self.ui.transcript['rows'][:1],
                       warnings=['Could not process meeting audio.'], partial_recovery=True)
        self.ui.events.put(('done', partial))
        self.ui.poll()
        self.cancel_callbacks()
        self.mocks['askyesno'].assert_not_called()
        self.assertEqual(self.ui.page, 'transcript')
        self.assertIn('Partial transcript', self.ui.status.get())
        self.assertTrue(folder.exists())
        save_json(folder / 'transcript.json', partial)
        self.ui.load_meeting(folder)
        self.assertIn('Partial transcript', self.ui.status.get())

    def test_short_transcript_can_be_discarded_to_recoverable_folder(self):
        folder = self.load_fixture()
        short = dict(self.ui.transcript, rows=self.ui.transcript['rows'][:1])
        self.mocks['askyesno'].return_value = True
        self.ui.events.put(('done', short))
        self.ui.poll()
        self.cancel_callbacks()
        self.assertTrue((self.meetings / 'Discarded' / folder.name / 'meeting.json').exists())
        self.assertFalse(folder.exists())
        self.assertIsNone(self.ui.folder)
        self.assertEqual(self.ui.page, 'capture')
        self.assertEqual(self.ui.status.get(), 'Meeting moved to Discarded.')

    def test_short_transcript_kept_by_default_and_long_one_not_asked(self):
        folder = self.load_fixture()
        short = dict(self.ui.transcript, rows=self.ui.transcript['rows'][:1])
        self.ui.events.put(('done', short))
        self.ui.poll()
        self.cancel_callbacks()
        self.assertTrue(folder.exists())
        self.assertEqual(self.ui.page, 'transcript')
        self.mocks['askyesno'].assert_called_once()
        self.mocks['askyesno'].reset_mock()
        long = dict(self.ui.transcript, rows=[{'start': 0, 'end': 1, 'speaker': 'You', 'text': 'word ' * 25}])
        self.ui.events.put(('done', long))
        self.ui.poll()
        self.cancel_callbacks()
        self.mocks['askyesno'].assert_not_called()

    def test_failed_discard_keeps_meeting_open(self):
        folder = self.load_fixture()
        (self.meetings / 'Discarded' / folder.name).mkdir(parents=True)
        short = dict(self.ui.transcript, rows=self.ui.transcript['rows'][:1])
        self.mocks['askyesno'].return_value = True
        self.ui.events.put(('done', short))
        self.ui.poll()
        self.cancel_callbacks()
        self.mocks['showerror'].assert_called_once()
        self.assertEqual(self.ui.folder, folder)
        self.assertTrue((folder / 'meeting.json').exists())
        self.assertEqual(self.ui.page, 'transcript')

    def test_recording_dot_pulses_only_while_active(self):
        from signal_theme import RecordingDot, RECORDING, RECORDING_DIM, LINE
        dot = RecordingDot(self.ui)
        self.assertEqual(dot.fill, LINE)
        dot.set_active(True)
        self.assertEqual(dot.fill, RECORDING)
        for _ in range(5):
            dot.tick()
        self.assertEqual(dot.fill, RECORDING_DIM)
        dot.set_active(False)
        dot.tick()
        self.assertEqual(dot.fill, LINE)

    def test_capture_page_dot_follows_recording_state(self):
        self.assertFalse(self.ui.recording_dot.active)
        self.ui.recorder = SimpleNamespace()
        self.ui.set_busy(False)
        self.assertTrue(self.ui.recording_dot.active)
        self.ui.recorder = None
        self.ui.set_busy(False)
        self.assertFalse(self.ui.recording_dot.active)

    def test_capture_privacy_defaults_on_without_saved_setting(self):
        self.assertTrue(self.ui.hide_capture.get())

    def test_saved_capture_privacy_off_is_respected(self):
        settings = self.root / 'Settings'
        settings.mkdir(parents=True, exist_ok=True)
        (settings / 'settings.json').write_text(
            json.dumps({'output': str(self.meetings), 'hide_from_capture': False}), encoding='utf-8')
        other = app_module.App()
        other.withdraw()

        def cancel_other_callbacks():
            for callback in other.tk.splitlist(other.tk.call('after', 'info')):
                other.after_cancel(callback)

        self.addCleanup(lambda: (cancel_other_callbacks(), other.destroy()))
        cancel_other_callbacks()
        self.assertFalse(other.hide_capture.get())

    def test_default_capture_privacy_failure_unchecks_and_shows_note(self):
        before = self.ui.status.get()
        with patch.object(app_module, 'exclude_from_capture', return_value=False):
            self.ui.apply_capture_privacy(save=False)
        self.assertEqual(self.ui.status.get(), before)
        self.assertFalse(self.ui.capture_hidden)
        self.assertFalse(self.ui.hide_capture.get())
        self.assertIn('Not hidden', self.ui.capture_privacy_note.cget('text'))
        self.assertTrue(self.ui.capture_privacy_note.winfo_manager())
        self.assertNotIn('hide_from_capture', self.ui.saved_devices)
        self.ui.persist_settings()
        saved = json.loads((self.root / 'Settings' / 'settings.json').read_text(encoding='utf-8'))
        self.assertNotIn('hide_from_capture', saved)

    def test_recording_settings_save_does_not_record_default_capture_choice(self):
        self.ui.persist_settings()
        saved = json.loads((self.root / 'Settings' / 'settings.json').read_text(encoding='utf-8'))
        self.assertNotIn('hide_from_capture', saved)

    def test_explicit_capture_toggle_is_saved_and_remembered(self):
        with patch.object(app_module, 'exclude_from_capture', return_value=True):
            self.ui.hide_capture.set(False)
            self.ui.apply_capture_privacy()
        path = self.root / 'Settings' / 'settings.json'
        self.assertIs(json.loads(path.read_text(encoding='utf-8'))['hide_from_capture'], False)
        self.assertIs(self.ui.saved_devices['hide_from_capture'], False)
        self.ui.persist_settings()
        self.assertIs(json.loads(path.read_text(encoding='utf-8'))['hide_from_capture'], False)

    def test_saved_capture_privacy_reports_unsupported_at_startup(self):
        self.ui.saved_devices['hide_from_capture'] = True
        with patch.object(app_module, 'exclude_from_capture', return_value=False):
            self.ui.apply_capture_privacy(save=False)
        self.assertIn('not available', self.ui.status.get())
        self.assertTrue(self.ui.hide_capture.get())
        self.assertIs(self.ui.saved_devices['hide_from_capture'], True)
        self.assertIn('Not hidden', self.ui.capture_privacy_note.cget('text'))
        self.assertTrue(self.ui.capture_privacy_note.winfo_manager())

    def test_capture_privacy_note_clears_on_success(self):
        with patch.object(app_module, 'exclude_from_capture', return_value=False):
            self.ui.apply_capture_privacy(save=False)
        self.assertTrue(self.ui.capture_privacy_note.winfo_manager())
        with patch.object(app_module, 'exclude_from_capture', return_value=True):
            self.ui.hide_capture.set(True)
            self.ui.apply_capture_privacy()
        self.assertTrue(self.ui.capture_hidden)
        self.assertEqual(self.ui.capture_privacy_note.cget('text'), '')
        self.assertFalse(self.ui.capture_privacy_note.winfo_manager())

    def test_capture_privacy_note_clears_when_user_turns_it_off(self):
        with patch.object(app_module, 'exclude_from_capture', return_value=False):
            self.ui.hide_capture.set(True)
            self.ui.apply_capture_privacy()
            self.assertTrue(self.ui.capture_privacy_note.winfo_manager())
            self.ui.hide_capture.set(False)
            self.ui.apply_capture_privacy()
        self.assertFalse(self.ui.capture_privacy_note.winfo_manager())
        self.assertIn('visible', self.ui.status.get())

    def test_capture_privacy_setting_persists_and_reports_unavailable(self):
        with patch.object(app_module, 'exclude_from_capture', return_value=False) as exclude:
            self.ui.hide_capture.set(True)
            self.ui.apply_capture_privacy()
        exclude.assert_called_once()
        self.assertTrue(exclude.call_args.args[1])
        saved = json.loads((self.root / 'Settings' / 'settings.json').read_text(encoding='utf-8'))
        self.assertTrue(saved['hide_from_capture'])
        self.assertIn('not available', self.ui.status.get())
        self.assertTrue(self.ui.hide_capture.get())
        self.assertIn('Not hidden', self.ui.capture_privacy_note.cget('text'))

    def test_capture_privacy_reports_hidden_and_visible(self):
        with patch.object(app_module, 'exclude_from_capture', return_value=True):
            self.ui.hide_capture.set(True)
            self.ui.apply_capture_privacy()
            self.assertEqual(self.ui.status.get(), 'MeetingScribe is hidden from screen sharing.')
            self.ui.hide_capture.set(False)
            self.ui.apply_capture_privacy()
            self.assertEqual(self.ui.status.get(), 'MeetingScribe is visible in screen sharing.')

    def test_failed_capture_privacy_disable_is_reported(self):
        with patch.object(app_module, 'exclude_from_capture', return_value=True):
            self.ui.hide_capture.set(True)
            self.ui.apply_capture_privacy()
        with patch.object(app_module, 'exclude_from_capture', return_value=False):
            self.ui.hide_capture.set(False)
            self.ui.apply_capture_privacy()
        self.assertIn('could not be made visible', self.ui.status.get())
        self.assertTrue(self.ui.capture_hidden)

    def test_busy_and_recording_block_navigation_and_mutating_actions(self):
        folder = self.load_fixture()
        transcript = self.ui.transcript
        self.ui.tree.selection_set('1')
        device_calls = self.mocks['get_devices'].call_count
        for busy, recording in [(True, False), (False, True)]:
            with self.subTest(busy=busy, recording=recording):
                self.ui.show_page('capture')
                self.ui.recorder = SimpleNamespace() if recording else None
                self.ui.set_busy(busy)
                for control in [self.ui.start_btn, self.ui.refresh_btn, self.ui.new_btn,
                                self.ui.library_btn, self.ui.settings_btn, self.ui.open_btn,
                                self.ui.choose_btn, self.ui.save_btn, self.ui.rename_btn,
                                self.ui.edit_btn, self.ui.copy_btn, self.ui.retry_btn, self.ui.mic, self.ui.output]:
                    self.assertTrue(control.instate(['disabled']))
                self.assertEqual(self.ui.stop_btn.instate(['disabled']), not recording)
                self.ui.start()
                self.ui.refresh()
                self.ui.open_meeting()
                self.ui.choose_location()
                self.ui.rename()
                self.ui.save()
                self.ui.copy_markdown()
                self.ui.new_meeting()
                self.ui.show_library()
                self.ui.show_page('settings')
                self.ui.load_meeting(self.root / 'does-not-exist')
                self.ui.close()
                self.assertEqual(self.ui.page, 'capture')
                self.assertEqual(self.ui.folder, folder)
                self.assertIs(self.ui.transcript, transcript)
                self.assertTrue(self.ui.winfo_exists())
                self.ui.recorder = None
                self.ui.set_busy(False)
        self.assertEqual(self.mocks['get_devices'].call_count, device_calls)
        for name in ['Recorder', 'askdirectory', 'askopenfilename', 'askstring', 'showerror']:
            self.mocks[name].assert_not_called()
        self.mocks['askyesno'].assert_called_once()
        self.mocks['askyesnocancel'].assert_called_once()

    def test_meeting_title_updates_during_recording_without_renaming_folder(self):
        folder = self.load_fixture()
        self.ui.transcript = None
        self.ui.recorder = SimpleNamespace()
        self.ui.set_busy(False)
        self.assertTrue(self.ui.title_entry.instate(['!disabled']))
        self.ui.title_var.set('Quarterly review — revised')
        self.ui.persist_meeting_title()
        manifest = json.loads((folder / 'meeting.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['title'], 'Quarterly review — revised')
        self.assertEqual(self.ui.folder, folder)
        self.assertTrue(folder.exists())
        self.ui.recorder = None

    def test_renamed_completed_meeting_updates_exports(self):
        folder = self.load_fixture()
        self.ui.title_var.set('A new meeting name')
        self.ui.persist_meeting_title()
        text = transcript_paths(folder, self.ui.transcript['title'])[0].read_text(encoding='utf-8-sig')
        self.assertTrue(text.startswith('A new meeting name'))
        self.assertEqual(self.ui.transcript['title'], 'A new meeting name')
        self.assertEqual(self.ui.folder, folder)

    def test_close_recording_offers_save_only_transcribe_or_cancel(self):
        self.load_fixture()
        self.ui.recorder = SimpleNamespace()
        self.ui.set_busy(False)
        with patch.object(self.ui, 'stop') as stop:
            for answer in (None, True, False):
                self.mocks['askyesnocancel'].return_value = answer
                stop.reset_mock()
                self.ui.close()
                if answer is None:
                    stop.assert_not_called()
                else:
                    stop.assert_called_once()
                    self.assertEqual(self.ui.close_after_processing, answer)
                    self.assertEqual(self.ui.close_after_audio, not answer)
        self.ui.recorder = None

    def test_save_only_close_waits_for_stopped_event_and_skips_transcription(self):
        self.load_fixture()
        self.ui.recorder = SimpleNamespace()
        self.ui.close_after_audio = True
        self.ui.set_busy(True)
        with patch.object(self.ui, 'destroy') as destroy, patch.object(self.ui, 'transcribe') as transcribe:
            self.ui.events.put(('stopped', None))
            self.ui.poll()
            destroy.assert_called_once()
            transcribe.assert_not_called()
        self.ui.recorder = None

    def test_failed_start_keeps_previous_meeting_transcript_and_selection(self):
        folder = self.load_fixture()
        transcript, manifest = self.ui.transcript, self.ui.manifest
        self.ui.tree.selection_set('2')
        old_json = (folder / 'transcript.json').read_bytes()
        recorder = self.mocks['Recorder']
        recorder.side_effect = None
        recorder.return_value.start.side_effect = RuntimeError('Synthetic device unavailable')
        self.ui.start()
        recorder.return_value.start.assert_called_once()
        self.mocks['showerror'].assert_called_once()
        self.assertIsNone(self.ui.recorder)
        self.assertFalse(self.ui.busy)
        self.assertEqual(self.ui.folder, folder)
        self.assertIs(self.ui.transcript, transcript)
        self.assertIs(self.ui.manifest, manifest)
        self.assertEqual(self.ui.tree.selection(), ('2',))
        self.assertEqual(self.ui.tree.get_children(), ('0', '1', '2', '3'))
        self.assertEqual((folder / 'transcript.json').read_bytes(), old_json)
        self.assertEqual(list(self.root.rglob('*.wav')), [])

    def test_new_save_location_does_not_retarget_open_meeting(self):
        current = self.load_fixture()
        destination = self.root / 'New recordings'
        self.mocks['askdirectory'].return_value = str(destination)
        self.ui.choose_location()
        self.assertEqual(self.ui.output_root, destination)
        self.assertEqual(self.ui.folder, current)
        self.assertEqual(self.ui.location.get(), str(current))
        self.assertEqual(self.ui.root_location.get(), str(destination))
        self.assertEqual(self.ui.location_caption.cget('text'), 'CURRENT MEETING FOLDER')
        with patch.object(app_module.sys, 'platform', 'win32'):
            self.ui.show_files()
            self.mocks['startfile'].assert_called_with(str(current))
            self.ui.show_page('settings')
            self.assertEqual(self.ui.location.get(), str(destination))
            self.assertEqual(self.ui.location_caption.cget('text'), 'SAVE NEW MEETINGS TO')
            self.ui.show_files()
            self.mocks['startfile'].assert_called_with(str(destination))
        settings = json.loads((self.root / 'Settings' / 'settings.json').read_text(encoding='utf-8'))
        self.assertEqual(settings['output'], str(destination))

    def test_automatic_and_explicit_other_speaker_counts(self):
        for value, expected in [('Automatic', 0), ('0', 0), ('1', 1), ('30', 30)]:
            with self.subTest(value=value):
                self.ui.count_var.set(value)
                self.assertEqual(self.ui.speaker_count(), expected)
        for invalid in ['-1', '31', '2.5', '', 'everyone']:
            with self.subTest(invalid=invalid):
                self.ui.count_var.set(invalid)
                with self.assertRaises(ValueError):
                    self.ui.speaker_count()

    def test_live_preview_start_failure_does_not_fail_recording(self):
        recorder = self.mocks['Recorder']
        recorder.side_effect = None
        with patch.object(app_module, 'LiveSession') as live:
            live.return_value.start.side_effect = OSError('Synthetic worker failure')
            self.ui.start()
        self.assertIs(self.ui.recorder, recorder.return_value)
        self.assertIsNone(self.ui.live_session)
        self.assertIn('Recording continues', self.ui.live_status.get())
        self.mocks['showerror'].assert_not_called()
        self.assertTrue(self.ui.live_toggle.instate(['disabled']))
        self.ui.recorder = None

    def test_live_preview_can_be_disabled_before_recording(self):
        self.mocks['Recorder'].side_effect = None
        self.ui.live_enabled.set(False)
        with patch.object(app_module, 'LiveSession') as live:
            self.ui.start()
            live.assert_not_called()
        self.assertIsNotNone(self.ui.recorder)
        self.assertFalse(self.ui.manifest['live_preview_enabled'])
        self.assertIn('off', self.ui.live_status.get())
        self.ui.recorder = None

    def test_live_text_is_read_only_and_does_not_replace_final_transcript(self):
        self.load_fixture()
        final = self.ui.transcript
        self.ui.update_live_view({'state': 'Draft', 'rows': [
            {'start': 4, 'speaker': 'Meeting audio', 'text': 'Synthetic live draft'}]})
        self.assertIn('[00:00:04] Meeting audio: Synthetic live draft', self.ui.live_text.get('1.0', 'end'))
        self.assertEqual(str(self.ui.live_text.cget('state')), 'disabled')
        self.assertIs(self.ui.transcript, final)
        self.ui.update_live_view({'state': 'Worker stopped', 'rows': None})
        self.assertIn('Synthetic live draft', self.ui.live_text.get('1.0', 'end'))

    def test_live_names_can_change_during_recording_without_losing_focus_or_audio(self):
        folder = self.load_fixture()
        final = self.ui.transcript
        self.ui.recorder = SimpleNamespace()
        self.ui.set_busy(False)
        rows = [{'start': 4, 'end': 6, 'speaker': 'live:1', 'text': 'Synthetic live draft'}]
        self.ui.update_live_view({'state': 'Draft', 'rows': rows, 'speakers': ['live:1']})
        entry = self.ui.live_name_entries['live:1']
        self.assertTrue(entry.instate(['!disabled']))
        self.ui.live_name_vars['live:1'].set('Zoë')
        self.assertTrue(self.ui.persist_live_names())
        self.assertIn('Zoë: Synthetic live draft', self.ui.live_text.get('1.0', 'end'))
        self.ui.update_live_view({'state': 'Draft', 'rows': rows, 'speakers': ['live:1', 'live:2']})
        self.assertIs(self.ui.live_name_entries['live:1'], entry)
        self.assertEqual(self.ui.live_name_vars['live:1'].get(), 'Zoë')
        self.assertIs(self.ui.transcript, final)
        saved = json.loads((folder / 'meeting.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['live_names'], {'live:1': 'Zoë'})
        self.ui.live_name_vars['live:1'].set('Alex')
        self.ui.persist_live_names()
        self.assertIn('Alex:', self.ui.live_text.get('1.0', 'end'))
        self.ui.live_name_vars['live:1'].set('')
        self.ui.persist_live_names()
        self.assertIn('Speaker 1:', self.ui.live_text.get('1.0', 'end'))
        self.ui.recorder = None
        self.ui.new_meeting()
        self.assertFalse(self.ui.live_name_vars)

    def test_live_name_save_failure_is_visible_and_keeps_typed_name(self):
        self.load_fixture()
        self.ui.recorder = SimpleNamespace()
        self.ui.sync_live_speakers(['live:1'])
        self.ui.live_name_vars['live:1'].set('Alex')
        with patch.object(app_module, 'save_json', side_effect=OSError('Synthetic disk failure')):
            self.assertFalse(self.ui.persist_live_names())
        self.assertIn('not saved', self.ui.name_save_status.get())
        self.assertEqual(self.ui.live_name_vars['live:1'].get(), 'Alex')
        self.assertTrue(self.ui.persist_live_names())
        self.ui.recorder = None

    def test_loaded_row_selection_renames_matching_speaker_in_all_exports(self):
        folder = self.load_fixture()
        self.assertEqual(self.ui.page, 'transcript')
        self.assertEqual(self.ui.timer.cget('text'), '00:01:35')
        self.assertEqual(self.ui.tree.get_children(), ('0', '1', '2', '3'))
        self.ui.tree.selection_set('3')
        self.mocks['askstring'].return_value = '  Zoë Chen  '
        self.ui.rename()
        self.assertEqual(self.ui.transcript['names'], {'Speaker 1': 'Zoë Chen'})
        self.assertEqual([r['speaker'] for r in self.ui.transcript['rows']],
                         ['You', 'Speaker 1', 'Speaker 2', 'Speaker 1'])
        saved = json.loads((folder / 'transcript.json').read_text(encoding='utf-8'))
        self.assertEqual(saved, self.ui.transcript)
        exported = transcript_paths(folder, self.ui.transcript['title'])[0].read_text(encoding='utf-8-sig')
        self.assertEqual(exported.count('Zoë Chen:'), 2)
        self.assertIn('[00:00:07] Speaker 2: I will check the dates.', exported)
        self.assertIn('café', exported)
        with zipfile.ZipFile(transcript_paths(folder, self.ui.transcript['title'])[1]) as document:
            xml = document.read('word/document.xml').decode('utf-8')
            self.assertEqual(xml.count('Zoë Chen:'), 2)
        self.mocks['showerror'].assert_not_called()

    def test_new_meeting_clears_view_without_deleting_saved_files(self):
        folder = self.load_fixture()
        saved = {path.name: path.read_bytes() for path in folder.iterdir()}
        self.ui.new_meeting()
        self.assertIsNone(self.ui.folder)
        self.assertIsNone(self.ui.transcript)
        self.assertEqual(self.ui.tree.get_children(), ())
        self.assertEqual(self.ui.page, 'capture')
        self.assertEqual(self.ui.timer.cget('text'), '00:00:00')
        self.assertEqual(self.ui.title_var.get(), 'Untitled meeting')
        self.assertEqual(self.ui.location.get(), str(self.meetings))
        self.assertTrue(self.ui.title_entry.instate(['!disabled']))
        self.assertTrue(self.ui.save_btn.instate(['disabled']))
        self.assertTrue(self.ui.retry_btn.instate(['disabled']))
        self.assertEqual({path.name: path.read_bytes() for path in folder.iterdir()}, saved)

    def test_library_skips_broken_manifest_and_opens_selected_meeting(self):
        folder = self.fixture()
        broken = self.meetings / 'broken'
        broken.mkdir()
        (broken / 'meeting.json').write_text('{broken', encoding='utf-8')
        self.ui.show_library()
        self.assertEqual(self.ui.page, 'library')
        self.assertEqual(len(self.ui.library_tree.get_children()), 1)
        self.assertIn('1 unreadable folders skipped', self.ui.library_note.cget('text'))
        key = self.ui.library_tree.get_children()[0]
        self.ui.library_tree.selection_set(key)
        self.ui.open_library_selection()
        self.assertEqual(self.ui.folder, folder)
        self.assertEqual(self.ui.page, 'transcript')
        self.assertEqual(len(self.ui.tree.get_children()), 4)
        self.mocks['showerror'].assert_not_called()

    def _spawn_app(self):
        other = app_module.App()
        other.withdraw()

        def cleanup():
            for callback in other.tk.splitlist(other.tk.call('after', 'info')):
                other.after_cancel(callback)
            if other.winfo_exists():
                other.destroy()

        self.addCleanup(cleanup)
        for callback in other.tk.splitlist(other.tk.call('after', 'info')):
            other.after_cancel(callback)
        return other

    def _wait_for_event(self, timeout=2.0):
        deadline = time.monotonic() + timeout
        while self.ui.events.empty() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.ui.events.empty(), 'Timed out waiting for background worker event.')

    def test_iconbitmap_skipped_on_non_windows(self):
        with patch.object(app_module.sys, 'platform', 'linux'), \
                patch.object(app_module.App, 'iconbitmap') as iconbitmap:
            self._spawn_app()
        iconbitmap.assert_not_called()

    def test_style_titlebar_guards_non_windows_and_zero_handle(self):
        import ctypes
        fake_windll = SimpleNamespace(dwmapi=SimpleNamespace(DwmSetWindowAttribute=MagicMock()))
        with patch.object(app_module.sys, 'platform', 'linux'), \
                patch.object(app_module, 'top_level_handle', return_value=1234) as handle_mock, \
                patch.object(ctypes, 'windll', fake_windll, create=True):
            self.ui.style_titlebar()
        handle_mock.assert_not_called()
        fake_windll.dwmapi.DwmSetWindowAttribute.assert_not_called()

        with patch.object(app_module.sys, 'platform', 'win32'), \
                patch.object(app_module, 'top_level_handle', return_value=0), \
                patch.object(ctypes, 'windll', fake_windll, create=True):
            self.ui.style_titlebar()
        fake_windll.dwmapi.DwmSetWindowAttribute.assert_not_called()

        with patch.object(app_module.sys, 'platform', 'win32'), \
                patch.object(app_module, 'top_level_handle', return_value=4242), \
                patch.object(ctypes, 'windll', fake_windll, create=True):
            self.ui.style_titlebar()
        fake_windll.dwmapi.DwmSetWindowAttribute.assert_called_once()
        self.assertEqual(fake_windll.dwmapi.DwmSetWindowAttribute.call_args.args[:2], (4242, 20))

    def test_show_files_guards_non_windows_and_mkdir_errors(self):
        with patch.object(app_module.sys, 'platform', 'linux'):
            self.ui.show_files()
        self.mocks['startfile'].assert_not_called()
        self.assertIn(str(self.meetings), self.ui.status.get())
        self.mocks['showerror'].assert_not_called()

        with patch.object(Path, 'mkdir', side_effect=OSError('Read-only filesystem')):
            self.ui.show_files()
        self.mocks['showerror'].assert_called_once()

    def test_report_startup_error_guards_non_windows_and_uses_messagebox_on_win32(self):
        import ctypes
        stderr_buf = io.StringIO()
        with patch.object(app_module.sys, 'platform', 'linux'), redirect_stderr(stderr_buf):
            log_path = app_module.report_startup_error('Synthetic crash traceback')
        self.assertIsNotNone(log_path)
        self.assertEqual(log_path.read_text(encoding='utf-8'), 'Synthetic crash traceback')
        self.assertIn('MeetingScribe could not open.', stderr_buf.getvalue())

        fake_windll = SimpleNamespace(user32=SimpleNamespace(MessageBoxW=MagicMock()))
        with patch.object(app_module.sys, 'platform', 'win32'), \
                patch.object(ctypes, 'windll', fake_windll, create=True):
            log_path = app_module.report_startup_error('Win32 crash traceback')
        self.assertEqual(log_path.read_text(encoding='utf-8'), 'Win32 crash traceback')
        fake_windll.user32.MessageBoxW.assert_called_once()
        self.assertIn(str(log_path), fake_windll.user32.MessageBoxW.call_args.args[1])

    def test_stop_worker_marshals_manifest_and_pending_writers_to_main_thread(self):
        import threading
        folder = self.load_fixture()
        self.ui.transcript = None
        self.ui.manifest['state'] = 'recording'
        release = threading.Event()
        live_writer = SimpleNamespace(is_alive=lambda: True)

        def fake_stop():
            release.wait(timeout=2.0)
            return 12.5

        self.ui.recorder = SimpleNamespace(
            stop=fake_stop,
            warnings={'Synthetic audio warning'},
            last_signal={'microphone': 1.0, 'meeting': 1.0},
            incomplete=True,
            threads={'microphone': live_writer},
        )
        self.ui.mic_meter['value'] = 0.7
        self.ui.out_meter['value'] = 0.5
        self.ui.stop()
        manifest_before_worker = dict(self.ui.manifest)
        release.set()
        self._wait_for_event()
        # Worker thread must NOT mutate UI state before poll() runs on the Tk main thread.
        self.assertEqual(self.ui.manifest, manifest_before_worker)
        self.assertEqual(self.ui.manifest['state'], 'recording')
        self.assertEqual(self.ui.pending_writers, [])

        self.ui.poll()
        self.cancel_callbacks()
        self.assertEqual(self.ui.manifest['state'], 'interrupted')
        self.assertEqual(self.ui.manifest['duration'], 12.5)
        self.assertIn('Synthetic audio warning', self.ui.manifest['warnings'])
        self.assertEqual(self.ui.pending_writers, [live_writer])
        self.assertEqual(self.ui.pending_writers_folder, folder)
        self.assertEqual(self.ui.mic_meter.level, 0)
        self.assertEqual(self.ui.out_meter.level, 0)
        saved = json.loads((folder / 'meeting.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['state'], 'interrupted')
        self.mocks['showerror'].assert_called_once()
        self.ui.pending_writers = []
        self.ui.pending_writers_folder = None

    def test_stop_worker_marshals_normal_stop_manifest_to_main_thread(self):
        import threading
        folder = self.load_fixture()
        self.ui.transcript = None
        self.ui.manifest['state'] = 'recording'
        release = threading.Event()

        def fake_stop():
            release.wait(timeout=2.0)
            return 42.0

        self.ui.recorder = SimpleNamespace(
            stop=fake_stop,
            warnings=set(),
            last_signal={'microphone': 1.0, 'meeting': 1.0},
            incomplete=False,
            threads={},
        )
        self.ui.stop()
        manifest_before_worker = dict(self.ui.manifest)
        release.set()
        self._wait_for_event()
        self.assertEqual(self.ui.manifest, manifest_before_worker)
        self.assertEqual(self.ui.manifest['state'], 'recording')
        with patch.object(self.ui, 'transcribe') as transcribe:
            self.ui.poll()
            self.cancel_callbacks()
            transcribe.assert_called_once()
        self.assertEqual(self.ui.manifest['state'], 'recorded')
        self.assertEqual(self.ui.manifest['duration'], 42.0)
        saved = json.loads((folder / 'meeting.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['state'], 'recorded')

    def test_close_protects_live_pending_writers_and_closes_when_finished(self):
        self.load_fixture()
        alive = [True]
        writer = SimpleNamespace(is_alive=lambda: alive[0])
        self.ui.pending_writers = [writer]

        self.mocks['askyesno'].return_value = False
        with patch.object(self.ui, 'destroy') as destroy:
            self.ui.close()
            destroy.assert_not_called()
        self.assertFalse(self.ui.close_after_audio)
        self.assertIn('still finishing', self.ui.status.get())

        self.mocks['askyesno'].return_value = True
        with patch.object(self.ui, 'destroy') as destroy:
            self.ui.close()
            destroy.assert_not_called()
            self.assertTrue(self.ui.close_after_audio)
            self.ui.poll()
            self.cancel_callbacks()
            destroy.assert_not_called()
            alive[0] = False
            self.ui.poll()
            self.cancel_callbacks()
            destroy.assert_called_once()
        self.assertEqual(self.ui.pending_writers, [])

    def test_finished_and_other_meeting_writers_do_not_block_unrelated_retry(self):
        folder_a = self.load_fixture()
        self.ui.pending_writers = [SimpleNamespace(is_alive=lambda: False)]
        self.ui.new_meeting()
        self.assertEqual(self.ui.pending_writers, [])

        self.ui.load_meeting(folder_a)
        alive = [True]
        writer_a = SimpleNamespace(is_alive=lambda: alive[0])
        self.ui.pending_writers = [writer_a]
        self.ui.pending_writers_folder = folder_a

        folder_b = self.fixture('2026-09-17_other')
        self.ui.load_meeting(folder_b)
        self.ui.transcript = None
        # Live writer for folder_a stays tracked for close(), but must NOT block retrying folder_b.
        self.assertEqual(self.ui.pending_writers, [writer_a])
        with patch.object(app_module, 'process_meeting', return_value=self.fixture_transcript()) as process:
            self.ui.transcribe()
            self._wait_for_event()
            self.ui.poll()
            self.cancel_callbacks()
            process.assert_called_once()
        self.mocks['showwarning'].assert_not_called()

        # Reloading folder_a while writer_a is still alive still blocks retrying folder_a.
        self.ui.load_meeting(folder_a)
        self.ui.transcript = None
        with patch.object(app_module, 'process_meeting') as process:
            self.ui.transcribe()
            process.assert_not_called()
        self.mocks['showwarning'].assert_called_once()

        # Once writer_a finishes, folder_a retries cleanly.
        alive[0] = False
        self.mocks['showwarning'].reset_mock()
        with patch.object(app_module, 'process_meeting', return_value=self.fixture_transcript()) as process:
            self.ui.transcribe()
            self._wait_for_event()
            self.ui.poll()
            self.cancel_callbacks()
            process.assert_called_once()
        self.mocks['showwarning'].assert_not_called()
        self.assertEqual(self.ui.pending_writers, [])

    def fixture_transcript(self):
        return {
            'title': 'Product review', 'created': '2026-09-16T09:00:00-07:00',
            'names': {}, 'warnings': [],
            'rows': [{'start': 0, 'end': 2, 'speaker': 'You', 'text': 'word ' * 25}],
        }

    def test_stop_preserves_live_name_save_failure_warning(self):
        self.load_fixture()
        self.ui.transcript = None
        self.ui.recorder = SimpleNamespace(
            stop=lambda: 5.0,
            warnings=set(),
            last_signal={'microphone': 1.0, 'meeting': 1.0},
            incomplete=False,
            threads={},
        )
        with patch.object(self.ui, 'persist_live_names', return_value=False):
            self.ui.stop()
            status_during_save = self.ui.status.get()
        self.assertIn('Speaker names could not be saved', status_during_save)
        self._wait_for_event()
        with patch.object(self.ui, 'transcribe'):
            self.ui.poll()
            self.cancel_callbacks()
        self.assertTrue(any('Speaker names could not be saved' in w for w in self.ui.manifest.get('warnings', [])))

    def test_close_after_processing_resets_on_error_stop_failed_and_stopped_error(self):
        long_transcript = self.fixture_transcript()
        for event in [
            ('error', 'Synthetic transcription failure'),
            ('stop_failed', 'Synthetic incomplete stop'),
            ('stopped', 'Synthetic audio disconnect'),
        ]:
            with self.subTest(event=event[0]):
                self.mocks['showerror'].reset_mock()
                self.mocks['showwarning'].reset_mock()
                self.load_fixture()
                self.ui.recorder = SimpleNamespace() if event[0] != 'error' else None
                self.ui.close_after_processing = True
                self.ui.set_busy(True)
                self.ui.events.put(event)
                self.ui.poll()
                self.cancel_callbacks()
                self.assertFalse(self.ui.close_after_processing)
                with patch.object(self.ui, 'destroy') as destroy:
                    self.ui.events.put(('done', long_transcript))
                    self.ui.poll()
                    self.cancel_callbacks()
                    destroy.assert_not_called()

    def test_startup_capture_privacy_preserves_refresh_warnings(self):
        cases = [
            ('missing_models', {'models_ready': False}, 'Setup needed:'),
            ('missing_devices', {'get_devices': ([], [])}, 'Connect an audio device,'),
            ('audio_error', {'get_devices_exc': RuntimeError('No WASAPI')}, 'Audio setup needed:'),
        ]
        for label, config, prefix in cases:
            with self.subTest(case=label):
                self.mocks['models_ready'].return_value = config.get('models_ready', True)
                self.mocks['get_devices'].side_effect = config.get('get_devices_exc')
                if 'get_devices' in config:
                    self.mocks['get_devices'].return_value = config['get_devices']
                else:
                    self.mocks['get_devices'].return_value = self.devices
                self.ui.refresh()
                warning_status = self.ui.status.get()
                self.assertTrue(warning_status.startswith(prefix), warning_status)
                self.ui.hide_capture.set(True)
                with patch.object(app_module, 'exclude_from_capture', return_value=True):
                    self.ui.apply_capture_privacy(save=False)
                self.assertTrue(self.ui.capture_hidden)
                self.assertEqual(self.ui.status.get(), warning_status)

                self.ui.saved_devices['hide_from_capture'] = True
                with patch.object(app_module, 'exclude_from_capture', return_value=False):
                    self.ui.apply_capture_privacy(save=False)
                self.assertEqual(self.ui.status.get(), warning_status)
                self.assertTrue(self.ui.capture_privacy_note.winfo_manager())
                self.ui.saved_devices.pop('hide_from_capture', None)
        self.mocks['models_ready'].return_value = True
        self.mocks['get_devices'].side_effect = None
        self.mocks['get_devices'].return_value = self.devices

    def test_capture_privacy_applies_even_when_settings_write_fails(self):
        call_order = []

        def fake_exclude(hwnd, enabled):
            call_order.append(('exclude', enabled))
            return True

        def failing_save(*args, **kwargs):
            call_order.append(('save',))
            raise OSError('Disk full')

        self.ui.hide_capture.set(True)
        with patch.object(app_module, 'exclude_from_capture', side_effect=fake_exclude), \
                patch.object(app_module, 'save_json', side_effect=failing_save):
            self.ui.apply_capture_privacy(save=True)
        self.assertEqual(call_order, [('exclude', True), ('save',)])
        self.assertTrue(self.ui.capture_hidden)
        self.assertIn('hidden from screen sharing', self.ui.status.get())
        self.assertIn('settings could not be saved', self.ui.status.get())

    def test_edit_dialog_applies_capture_privacy_when_hidden_enabled(self):
        self.load_fixture()
        self.ui.tree.selection_set('0')

        self.ui.hide_capture.set(True)
        with patch.object(app_module, 'top_level_handle', return_value=7777), \
                patch.object(app_module, 'exclude_from_capture', return_value=True) as exclude:
            self.ui.edit()
        dialogs = [w for w in self.ui.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertEqual(len(dialogs), 1)
        exclude.assert_called_once_with(7777, True)
        dialogs[0].destroy()

        self.ui.hide_capture.set(False)
        with patch.object(app_module, 'top_level_handle', return_value=7777), \
                patch.object(app_module, 'exclude_from_capture', return_value=True) as exclude:
            self.ui.edit()
        dialogs = [w for w in self.ui.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertEqual(len(dialogs), 1)
        exclude.assert_not_called()
        dialogs[0].destroy()

    def test_persist_meeting_title_failed_export_stays_retryable_and_cleans_superseded(self):
        folder = self.load_fixture()
        # Seed initial exports and raw audio files.
        old_txt, old_docx = app_module.export_transcript(folder, self.ui.transcript)
        mic_wav = folder / 'microphone.wav'
        meet_wav = folder / 'meeting.wav'
        mic_wav.write_bytes(b'RIFF' + b'\x00' * 80)
        meet_wav.write_bytes(b'RIFF' + b'\x00' * 80)

        self.ui.title_var.set('Board review')
        with patch.object(app_module, 'export_transcript', side_effect=PermissionError('Locked in Word')):
            self.ui.persist_meeting_title()
        self.mocks['showerror'].assert_called_once()
        # Neither manifest nor transcript title was mutated, so retrying works.
        self.assertEqual(self.ui.manifest['title'], 'Product review')
        self.assertEqual(self.ui.transcript['title'], 'Product review')
        self.assertTrue(old_txt.exists())
        self.assertTrue(old_docx.exists())

        self.mocks['showerror'].reset_mock()
        self.ui.persist_meeting_title()
        self.mocks['showerror'].assert_not_called()
        self.assertEqual(self.ui.manifest['title'], 'Board review')
        self.assertEqual(self.ui.transcript['title'], 'Board review')
        new_txt, new_docx = transcript_paths(folder, 'Board review')
        self.assertTrue(new_txt.exists())
        self.assertTrue(new_docx.exists())
        self.assertFalse(old_txt.exists())
        self.assertFalse(old_docx.exists())
        # Raw audio and JSON remain intact.
        self.assertTrue(mic_wav.exists())
        self.assertTrue(meet_wav.exists())
        self.assertTrue((folder / 'meeting.json').exists())
        self.assertTrue((folder / 'transcript.json').exists())

    def test_start_rejects_overlong_path_before_creating_folder(self):
        deep_root = self.root / ('a' * 110) / ('b' * 110)
        self.ui.output_root = deep_root
        self.ui.start()
        self.mocks['showerror'].assert_called_once()
        self.assertIn('too long', self.mocks['showerror'].call_args.args[1])
        self.mocks['Recorder'].assert_not_called()
        self.assertFalse(deep_root.exists())

    def test_failed_start_cleans_empty_folder_and_preserves_recorded_audio(self):
        before = set(self.meetings.iterdir())
        recorder = self.mocks['Recorder']
        recorder.side_effect = None
        recorder.return_value.start.side_effect = RuntimeError('Synthetic device unavailable')
        self.ui.start()
        self.mocks['showerror'].assert_called_once()
        self.assertEqual(set(self.meetings.iterdir()), before)

        # If audio bytes were already written before failure, preserve raw audio.
        self.mocks['showerror'].reset_mock()
        created = []

        def fake_recorder_init(folder, mic, out):
            created.append(folder)

            def start_with_audio():
                (folder / 'microphone.wav').write_bytes(b'RIFF' + b'\x01' * 100)
                raise RuntimeError('Second track failed')

            return SimpleNamespace(start=start_with_audio)

        recorder.side_effect = fake_recorder_init
        self.ui.start()
        self.mocks['showerror'].assert_called_once()
        self.assertEqual(len(created), 1)
        self.assertTrue((created[0] / 'microphone.wav').exists())

    def test_settings_load_handles_non_dict_and_missing_output(self):
        settings_path = self.root / 'Settings' / 'settings.json'
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text('["not", "a", "dict"]', encoding='utf-8')
        app_non_dict = self._spawn_app()
        self.assertEqual(app_non_dict.output_root, self.meetings)
        self.assertEqual(app_non_dict.saved_devices, {})

        settings_path.write_text(json.dumps({'hide_from_capture': False, 'live_preview': False}), encoding='utf-8')
        app_no_output = self._spawn_app()
        self.assertEqual(app_no_output.output_root, self.meetings)
        self.assertFalse(app_no_output.hide_capture.get())
        self.assertFalse(app_no_output.live_enabled.get())

    def test_load_meeting_validates_transcript_before_mutating_state(self):
        good_folder = self.load_fixture()
        good_manifest = self.ui.manifest
        good_transcript = self.ui.transcript

        bad_payloads = [
            ('missing_rows', {'title': 'Bad'}),
            ('non_list_rows', {'title': 'Bad', 'rows': 'not-a-list'}),
            ('non_dict_transcript', ['not', 'a', 'dict']),
            ('malformed_row', {'title': 'Bad', 'rows': [{'start': 0, 'speaker': 'You'}]}),
            ('non_string_title', {'title': 123, 'rows': []}),
            ('null_title', {'title': None, 'rows': []}),
            ('non_string_created', {'title': 'Bad', 'created': 999, 'rows': []}),
            ('non_string_name_value', {'title': 'Bad', 'names': {'Speaker 1': 42}, 'rows': []}),
            ('non_string_warning_item', {'title': 'Bad', 'warnings': [123], 'rows': []}),
        ]
        for name, payload in bad_payloads:
            with self.subTest(case=name):
                self.mocks['showerror'].reset_mock()
                bad_folder = self.meetings / f'bad_{name}'
                save_json(bad_folder / 'meeting.json', {'title': 'Bad meeting', 'duration': 10, 'warnings': []})
                save_json(bad_folder / 'transcript.json', payload)
                self.ui.load_meeting(bad_folder)
                self.mocks['showerror'].assert_called_once()
                self.assertEqual(self.ui.folder, good_folder)
                self.assertIs(self.ui.manifest, good_manifest)
                self.assertIs(self.ui.transcript, good_transcript)
                self.assertEqual(self.ui.tree.get_children(), ('0', '1', '2', '3'))

    def test_poll_defers_close_on_stopped_and_done_while_earlier_writers_alive(self):
        # Case 1: 'stopped' with close_after_audio=True must not destroy or transcribe while an earlier writer is alive.
        folder_a = self.fixture('2026-09-16_a')
        folder_b = self.fixture('2026-09-16_b')
        self.ui.load_meeting(folder_b)
        alive = [True]
        writer_a = SimpleNamespace(is_alive=lambda: alive[0])
        self.ui._register_pending_writers([writer_a], folder_a)
        self.ui.recorder = SimpleNamespace()
        self.ui.close_after_audio = True
        self.ui.set_busy(True)
        with patch.object(self.ui, 'destroy') as destroy, patch.object(self.ui, 'transcribe') as transcribe:
            self.ui.events.put(('stopped', None))
            self.ui.poll()
            self.cancel_callbacks()
            destroy.assert_not_called()
            transcribe.assert_not_called()
            self.assertTrue(self.ui.close_after_audio)
            self.assertIn('Waiting for audio saving', self.ui.status.get())
            alive[0] = False
            self.ui.poll()
            self.cancel_callbacks()
            destroy.assert_called_once()

        # Case 2: 'done' with close_after_processing=True must defer close until earlier writer finishes.
        self.ui.load_meeting(folder_b)
        alive = [True]
        writer_a = SimpleNamespace(is_alive=lambda: alive[0])
        self.ui._register_pending_writers([writer_a], folder_a)
        self.ui.close_after_processing = True
        self.ui.close_after_audio = False
        self.ui.set_busy(True)
        with patch.object(self.ui, 'destroy') as destroy:
            self.ui.events.put(('done', self.fixture_transcript()))
            self.ui.poll()
            self.cancel_callbacks()
            destroy.assert_not_called()
            self.assertFalse(self.ui.close_after_processing)
            self.assertTrue(self.ui.close_after_audio)
            self.assertIn('Waiting for audio saving', self.ui.status.get())
            alive[0] = False
            self.ui.poll()
            self.cancel_callbacks()
            destroy.assert_called_once()

    def test_multiple_meetings_with_live_writers_track_folder_ownership_independently(self):
        folder_a = self.fixture('2026-09-16_multi_a')
        folder_b = self.fixture('2026-09-16_multi_b')
        folder_c = self.fixture('2026-09-16_multi_c')
        alive_a, alive_b = [True], [True]
        writer_a = SimpleNamespace(is_alive=lambda: alive_a[0])
        writer_b = SimpleNamespace(is_alive=lambda: alive_b[0])

        # Meeting A stops incomplete -> writer_a registered for folder_a.
        self.ui.load_meeting(folder_a)
        self.ui.events.put(('stop_failed', {'message': 'A incomplete', 'pending_writers': [writer_a], 'folder': folder_a}))
        self.ui.poll()
        self.cancel_callbacks()

        # Meeting B stops incomplete -> writer_b registered for folder_b without losing folder_a ownership.
        self.ui.load_meeting(folder_b)
        self.ui.events.put(('stop_failed', {'message': 'B incomplete', 'pending_writers': [writer_b], 'folder': folder_b}))
        self.ui.poll()
        self.cancel_callbacks()

        # Reloading folder_a must still be blocked by writer_a.
        self.ui.load_meeting(folder_a)
        self.ui.transcript = None
        self.mocks['showwarning'].reset_mock()
        with patch.object(app_module, 'process_meeting') as process:
            self.ui.transcribe()
            process.assert_not_called()
        self.mocks['showwarning'].assert_called_once()

        # Loading folder_b must still be blocked by writer_b.
        self.ui.load_meeting(folder_b)
        self.ui.transcript = None
        self.mocks['showwarning'].reset_mock()
        with patch.object(app_module, 'process_meeting') as process:
            self.ui.transcribe()
            process.assert_not_called()
        self.mocks['showwarning'].assert_called_once()

        # Unrelated folder_c is allowed to transcribe while both writer_a and writer_b are alive.
        self.ui.load_meeting(folder_c)
        self.ui.transcript = None
        self.mocks['showwarning'].reset_mock()
        with patch.object(app_module, 'process_meeting', return_value=self.fixture_transcript()) as process:
            self.ui.transcribe()
            self._wait_for_event()
            self.ui.poll()
            self.cancel_callbacks()
            process.assert_called_once()
        self.mocks['showwarning'].assert_not_called()

        # Finishing writer_a unblocks folder_a while folder_b stays blocked by writer_b.
        alive_a[0] = False
        self.ui.load_meeting(folder_a)
        self.ui.transcript = None
        with patch.object(app_module, 'process_meeting', return_value=self.fixture_transcript()) as process:
            self.ui.transcribe()
            self._wait_for_event()
            self.ui.poll()
            self.cancel_callbacks()
            process.assert_called_once()

        self.ui.load_meeting(folder_b)
        self.ui.transcript = None
        self.mocks['showwarning'].reset_mock()
        with patch.object(app_module, 'process_meeting') as process:
            self.ui.transcribe()
            process.assert_not_called()
        self.mocks['showwarning'].assert_called_once()
        alive_b[0] = False
        self.ui._alive_writers()

    def test_rename_validates_name_and_blocks_non_renamable_speakers(self):
        folder = self.fixture()
        transcript = json.loads((folder / 'transcript.json').read_text(encoding='utf-8'))
        transcript['rows'].append({'start': 13, 'end': 14, 'speaker': 'Uncertain speaker', 'text': 'Hmm.'})
        transcript['rows'].append({'start': 15, 'end': 16, 'speaker': 'Overlapping speakers', 'text': 'Both talked.'})
        save_json(folder / 'transcript.json', transcript)
        self.ui.load_meeting(folder)

        for idx in ('4', '5'):
            self.mocks['showinfo'].reset_mock()
            self.mocks['askstring'].reset_mock()
            self.ui.tree.selection_set(idx)
            self.ui.rename()
            self.mocks['showinfo'].assert_called_once()
            self.mocks['askstring'].assert_not_called()
            self.assertEqual(self.ui.transcript['names'], {})

        self.ui.tree.selection_set('1')
        # Cancel returns silently without error.
        self.mocks['askstring'].return_value = None
        self.ui.rename()
        self.mocks['showerror'].assert_not_called()
        self.assertEqual(self.ui.transcript['names'], {})

        # Empty, whitespace, overlong, and control characters are rejected.
        for bad_name in ('', '   \t  ', 'A' * 81, 'Alice\x07'):
            with self.subTest(bad_name=repr(bad_name)):
                self.mocks['showerror'].reset_mock()
                self.mocks['askstring'].return_value = bad_name
                self.ui.rename()
                self.mocks['showerror'].assert_called_once()
                self.assertEqual(self.ui.transcript['names'], {})

        # Valid name normalized via clean_name().
        self.mocks['showerror'].reset_mock()
        self.mocks['askstring'].return_value = '  Ada   Lovelace  '
        self.ui.rename()
        self.mocks['showerror'].assert_not_called()
        self.assertEqual(self.ui.transcript['names'], {'Speaker 1': 'Ada Lovelace'})

    def test_edit_rejects_blank_turn_and_collapses_embedded_newlines(self):
        folder = self.load_fixture()
        self.ui.tree.selection_set('0')
        self.ui.edit()
        dialogs = [w for w in self.ui.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertEqual(len(dialogs), 1)
        dialog = dialogs[0]
        self.addCleanup(lambda: dialog.destroy() if dialog.winfo_exists() else None)
        text_widget = next(w for w in dialog.winfo_children() if isinstance(w, tk.Text))
        actions = next(w for w in dialog.winfo_children() if isinstance(w, tk.Frame))
        save_btn = next(w for w in actions.winfo_children()
                        if isinstance(w, ttk.Button) and w.cget('text') == 'Save correction')

        text_widget.delete('1.0', 'end')
        text_widget.insert('1.0', '   \n\t  \n  ')
        save_btn.invoke()
        self.mocks['showerror'].assert_called_once()
        self.assertTrue(dialog.winfo_exists())
        self.assertEqual(self.ui.transcript['rows'][0]['text'], 'Let us review the plan.')

        self.mocks['showerror'].reset_mock()
        text_widget.delete('1.0', 'end')
        text_widget.insert('1.0', 'First line.\n\n  Second line.\r\nThird line.  ')
        save_btn.invoke()
        self.mocks['showerror'].assert_not_called()
        self.assertFalse(dialog.winfo_exists())
        self.assertEqual(self.ui.transcript['rows'][0]['text'], 'First line. Second line. Third line.')
        exported = transcript_paths(folder, self.ui.transcript['title'])[0].read_text(encoding='utf-8-sig')
        self.assertIn('[00:00:00] You: First line. Second line. Third line.\n', exported)

    def test_library_count_excludes_non_object_manifest(self):
        folder = self.fixture()
        broken = self.meetings / 'broken'
        broken.mkdir()
        save_json(broken / 'meeting.json', [])

        self.ui.show_library()

        self.assertIn('1 meetings', self.ui.library_note.cget('text'))
        self.assertIn('1 unreadable folders skipped', self.ui.library_note.cget('text'))
        key, = self.ui.library_tree.get_children()
        self.assertEqual(self.ui.library_folders, {key: folder})

    def test_speaker_rail_stays_hidden_until_live_speakers_arrive(self):
        self.assertFalse(self.ui.people_rail.winfo_manager())
        self.assertTrue(self.ui.live_empty.winfo_manager())
        self.ui.recorder = SimpleNamespace()
        self.ui.set_busy(False)
        self.ui.update_live_view({
            'state': 'Draft',
            'rows': [{'start': 2, 'end': 4, 'speaker': 'live:1', 'text': 'Hello there.'}],
            'speakers': ['live:1'],
        })
        self.assertTrue(self.ui.people_rail.winfo_manager())
        self.assertFalse(self.ui.live_empty.winfo_manager())
        self.ui.recorder = None
        self.ui.new_meeting()
        self.assertFalse(self.ui.people_rail.winfo_manager())
        self.assertTrue(self.ui.live_empty.winfo_manager())

    def test_pill_button_and_toggle_switch_respect_disabled_state(self):
        import tkinter as tk
        from signal_theme import PillButton, ToggleSwitch

        clicks = []
        btn = PillButton(self.ui, text='Test', command=lambda: clicks.append('btn'))
        self.assertTrue(btn.instate(['!disabled']))
        btn._on_click()
        self.assertEqual(clicks, ['btn'])
        btn.configure(state='disabled')
        self.assertTrue(btn.instate(['disabled']))
        self.assertEqual(btn.cget('state'), 'disabled')
        btn._on_click()
        self.assertEqual(clicks, ['btn'])

        var = tk.BooleanVar(value=True)
        toggle = ToggleSwitch(self.ui, text='Live', variable=var, command=lambda: clicks.append('toggle'))
        toggle._toggle()
        self.assertFalse(var.get())
        self.assertEqual(clicks, ['btn', 'toggle'])
        toggle.configure(state='disabled')
        self.assertTrue(toggle.instate(['disabled']))
        toggle._toggle()
        self.assertFalse(var.get())
        self.assertEqual(clicks, ['btn', 'toggle'])

    def test_widget_state_accepts_a_string_and_updates_interaction(self):
        from signal_theme import PillButton

        command = Mock()
        button = PillButton(self.ui, command=command)
        self.assertEqual(button.state('disabled'), ('disabled',))
        self.assertTrue(button.instate('disabled'))
        self.assertEqual(button.cget('cursor'), '')
        self.assertEqual(str(button.cget('takefocus')), '0')
        button._on_click()
        command.assert_not_called()

        self.assertEqual(button.state(['!disabled']), ())
        self.assertEqual(button.cget('cursor'), 'hand2')
        self.assertEqual(str(button.cget('takefocus')), '1')
        button._on_click()
        command.assert_called_once_with()

    def test_toggle_switch_reconfigures_command_and_variable(self):
        import tkinter as tk
        from signal_theme import ToggleSwitch

        old_var = tk.BooleanVar(self.ui, value=False)
        new_var = tk.BooleanVar(self.ui, value=True)
        old_command = Mock()
        new_command = Mock()
        toggle = ToggleSwitch(self.ui, variable=old_var, command=old_command)
        toggle.configure(command=new_command, variable=new_var)

        self.assertIs(toggle.cget('command'), new_command)
        self.assertIs(toggle.cget('variable'), new_var)
        with patch.object(toggle, '_redraw') as redraw:
            old_var.set(True)
            redraw.assert_not_called()
            toggle._toggle()
            toggle.configure(variable=new_var)
            redraw.reset_mock()
            new_var.set(True)
            redraw.assert_called_once_with()
        old_command.assert_not_called()
        new_command.assert_called_once_with()

        toggle.configure(command=None, variable=None)
        self.assertIsNone(toggle.cget('command'))
        self.assertFalse(toggle.cget('variable').get())
        self.assertEqual(new_var.trace_info(), [])
        current_var = toggle.cget('variable')
        toggle.destroy()
        self.assertEqual(current_var.trace_info(), [])

    def test_slim_scrollbar_hides_when_content_fits(self):
        from signal_theme import SlimScrollbar

        bar = SlimScrollbar(self.ui)
        bar.set(0.0, 1.0)
        self.assertEqual(bar.find_all(), ())
        bar.set(0.0, 0.5)
        self.assertTrue(bar.find_all())


if __name__ == '__main__':
    unittest.main()
