import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

import live_transcription
from live_transcription import (
    HeartbeatMonitor, LiveSession, MAX_VISIBLE_ROWS,
    draft_rows, read_window, run_worker, write_snapshot,
)


class LiveTests(unittest.TestCase):
    def make_audio(self, folder, seconds, channels=1, rate=1000, width=2, sample=b'\x01\x00'):
        path = Path(folder) / 'synthetic.wav'
        with wave.open(str(path), 'wb') as audio:
            audio.setnchannels(channels)
            audio.setsampwidth(width)
            audio.setframerate(rate)
            audio.writeframes(sample * int(seconds * rate * channels))
        return path

    def make_segmented_audio(self, folder, segments, channels=1, rate=1000):
        """Build a synthetic WAV from (seconds, int16_bytes_per_sample) tuples."""
        path = Path(folder) / 'segmented.wav'
        with wave.open(str(path), 'wb') as audio:
            audio.setnchannels(channels)
            audio.setsampwidth(2)
            audio.setframerate(rate)
            for seconds, sample in segments:
                audio.writeframes(sample * int(seconds * rate * channels))
        return path

    def test_preview_waits_for_complete_window_and_does_not_modify_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_audio(folder, 8)
            self.assertIsNone(read_window(path, 0))
            path = self.make_audio(folder, 18)
            original = hashlib.sha256(path.read_bytes()).hexdigest()
            first = read_window(path, 0)
            second = read_window(path, first[4])
            self.assertEqual((first[2], first[3], first[4]), (0, 0, 8))
            self.assertEqual((second[2], second[3], second[4]), (7, 8, 16))
            self.assertEqual(len(second[1]), 20000)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), original)

    def test_lag_skips_only_preview_backlog_with_bounded_window(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_audio(folder, 120)
            window = read_window(path, 0)
            self.assertTrue(window[5])
            self.assertEqual(window[3:5], (111, 119))
            self.assertLessEqual(len(window[1]), 20000)

    def test_multichannel_wav_is_accepted_and_non_16bit_still_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            for channels in (4, 6, 8):
                with self.subTest(channels=channels):
                    path = self.make_audio(folder, 12, channels=channels)
                    window = read_window(path, 0)
                    self.assertIsNotNone(window)
                    self.assertEqual(window[0].nchannels, channels)
                    self.assertEqual((window[2], window[3], window[4]), (0, 0, 8))
                    self.assertEqual(len(window[1]), 9 * 1000 * channels * 2)
            bad = self.make_audio(folder, 12, channels=1, width=1, sample=b'\x80')
            with self.assertRaises(ValueError):
                read_window(bad, 0)

    def test_quiescent_flush_emits_short_trailing_remote_audio_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_audio(folder, 12)
            first = read_window(path, 0)
            self.assertEqual(first[3:5], (0, 8))
            # While still growing (flush=False), 4s trailing speech waits for a full window.
            self.assertIsNone(read_window(path, 8, flush=False))
            # Once quiescent (flush=True), trailing 4s flushes with 1s lookbehind context.
            tail = read_window(path, 8, flush=True)
            self.assertIsNotNone(tail)
            self.assertEqual((tail[2], tail[3], tail[4], tail[5]), (7.0, 8.0, 12.0, False))
            self.assertEqual(len(tail[1]), 5 * 1000 * 2)
            # Re-reading after cursor reaches EOF produces nothing.
            self.assertIsNone(read_window(path, tail[4], flush=True))

    def test_loopback_zero_silence_gap_preserves_trailing_speech_without_false_skip(self):
        with tempfile.TemporaryDirectory() as folder:
            # 5s speech, 45s zero-padded loopback silence, then 4s speech (total 54s > MAX_LAG_SECONDS).
            speech = (500).to_bytes(2, 'little', signed=True)
            silence = b'\x00\x00'
            path = self.make_segmented_audio(folder, [(5, speech), (45, silence), (4, speech)])
            # Tick 1: preserves genuine speech at cursor=0 instead of skipping over it.
            w1 = read_window(path, 0, flush=False)
            self.assertIsNotNone(w1)
            self.assertEqual((w1[3], w1[4], w1[5]), (0.0, 8.0, False))
            # Tick 2: jumps cleanly across pure zero silence up to 50s without latching skipped.
            w2 = read_window(path, w1[4], flush=False)
            self.assertIsNotNone(w2)
            self.assertFalse(w2[5])
            self.assertEqual(w2[4], 49.0)
            self.assertEqual(w2[1], bytes(len(w2[1])))  # strictly pure silence -> instant bypass
            # Tick 3: once remote finishes speaking, quiescent flush captures 50..54s speech.
            w3 = read_window(path, w2[4], flush=True)
            self.assertIsNotNone(w3)
            self.assertEqual((w3[3], w3[4], w3[5]), (49.0, 54.0, False))
            self.assertTrue(live_transcription._has_signal(w3[1]))

    def test_leading_zero_silence_gap_advances_directly_to_new_speech(self):
        with tempfile.TemporaryDirectory() as folder:
            speech = (500).to_bytes(2, 'little', signed=True)
            silence = b'\x00\x00'
            # 45s pure zero silence followed by 10s speech (total 55s > MAX_LAG_SECONDS).
            path = self.make_segmented_audio(folder, [(45, silence), (10, speech)])
            window = read_window(path, 0, flush=False)
            self.assertIsNotNone(window)
            self.assertEqual((window[3], window[4], window[5]), (45.0, 53.0, False))

    def test_incomplete_header_and_payload_wait_without_claiming_speech(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'synthetic.wav'
            path.write_bytes(b'RIFF')
            self.assertIsNone(read_window(path, 0))
            path = self.make_audio(folder, 18)
            path.write_bytes(path.read_bytes()[:100])
            self.assertIsNone(read_window(path, 0))

    def test_read_window_tolerates_permission_error_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_audio(folder, 18)
            with patch.object(wave, 'open', side_effect=PermissionError('file locked by indexer')):
                self.assertIsNone(read_window(path, 0))

    def test_context_words_are_not_committed_twice_or_given_person_identity(self):
        words = [SimpleNamespace(start=6.8, end=7.2, word='earlier'),
                 SimpleNamespace(start=7.8, end=8.2, word='boundary'),
                 SimpleNamespace(start=8.2, end=8.8, word='later')]
        segments = [SimpleNamespace(words=words)]
        first = draft_rows(segments, 'meeting', 0, 0, 8)
        second = draft_rows(segments, 'meeting', 0, 8, 16)
        self.assertEqual(first[0]['text'], 'earlier')
        self.assertEqual(second[0]['text'], 'boundary later')
        self.assertEqual(second[0]['speaker'], 'Meeting audio')
        self.assertTrue(second[0]['provisional'])
        self.assertEqual(draft_rows(segments, 'microphone', 0, 8, 16)[0]['speaker'], 'You')

    def test_snapshots_bound_memory_and_sort_sources_in_time(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'preview.json'
            rows = [{'start': i, 'speaker': 'You', 'text': 'Synthetic'} for i in range(300, -1, -1)]
            write_snapshot(path, 'Draft', rows, skipped=True)
            result = json.loads(path.read_text())
            self.assertEqual(len(result['rows']), MAX_VISIBLE_ROWS)
            self.assertEqual(result['rows'][-1]['start'], 300)
            self.assertTrue(result['skipped_preview_audio'])

    def test_write_snapshot_retries_transient_permission_error_and_cleans_up_temp(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'preview.json'
            real_replace = Path.replace
            calls = {'count': 0, 'temp_names': []}

            def flaky_replace(self_path, target):
                calls['count'] += 1
                calls['temp_names'].append(self_path.name)
                if calls['count'] < 3:
                    raise PermissionError('reader holds preview.json')
                return real_replace(self_path, target)

            with patch.object(Path, 'replace', flaky_replace), \
                 patch.object(live_transcription.time, 'sleep'):
                write_snapshot(path, 'Recovered', [])
            self.assertEqual(calls['count'], 3)
            self.assertTrue(all(len(name) <= 21 for name in calls['temp_names']))
            self.assertEqual(json.loads(path.read_text())['state'], 'Recovered')
            self.assertEqual(list(Path(folder).glob('*.tmp')), [])

            # Exhausted retries clean up temporary file and propagate PermissionError.
            with patch.object(Path, 'replace', side_effect=PermissionError('permanently locked')), \
                 patch.object(live_transcription.time, 'sleep'):
                with self.assertRaises(PermissionError):
                    write_snapshot(path, 'Blocked', [])
            self.assertEqual(list(Path(folder).glob('*.tmp')), [])

    def test_worker_start_redirects_stderr_to_worker_log_and_closes_parent_handle(self):
        with tempfile.TemporaryDirectory() as folder:
            session = LiveSession(folder, folder)
            captured = {}

            def fake_popen(command, **kwargs):
                captured['command'] = command
                captured['stderr'] = kwargs['stderr']
                captured['stderr_closed_during_popen'] = kwargs['stderr'].closed
                return Mock()

            with patch.object(live_transcription.subprocess, 'Popen', side_effect=fake_popen):
                session.start()
            self.assertIsNot(captured['stderr'], subprocess.DEVNULL)
            self.assertEqual(Path(captured['stderr'].name), session.private / 'worker.log')
            self.assertFalse(captured['stderr_closed_during_popen'])
            self.assertTrue(captured['stderr'].closed)

    def test_run_worker_logs_traceback_and_survives_secondary_snapshot_permission_error(self):
        with tempfile.TemporaryDirectory() as folder:
            private = Path(folder) / '.live'
            private.mkdir()
            (private / 'heartbeat').touch()
            fake_stderr = io.StringIO()
            with patch.object(live_transcription, 'write_snapshot', side_effect=PermissionError('locked preview')), \
                 patch('local_whisper.whisper_model', side_effect=RuntimeError('synthetic model boom')), \
                 patch.object(live_transcription.sys, 'stderr', fake_stderr):
                code = run_worker(folder, folder)
            self.assertEqual(code, 1)
            self.assertIn('synthetic model boom', fake_stderr.getvalue())

            # When sys.stderr is None (frozen windowed build), error falls back to .live/worker.log.
            with patch.object(live_transcription, 'write_snapshot', side_effect=PermissionError('locked preview')), \
                 patch('local_whisper.whisper_model', side_effect=RuntimeError('windowed boom')), \
                 patch.object(live_transcription.sys, 'stderr', None):
                code = run_worker(folder, folder)
            self.assertEqual(code, 1)
            self.assertIn('windowed boom', (private / 'worker.log').read_text(encoding='utf-8'))

    def test_run_worker_flushes_quiescent_multichannel_remote_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / '.live'
            private.mkdir()
            heartbeat = private / 'heartbeat'
            heartbeat.touch()
            # 4 seconds (< 9s!) of 6-channel 16 kHz audible speech on meeting.wav.
            meeting_wav = root / 'meeting.wav'
            with wave.open(str(meeting_wav), 'wb') as audio:
                audio.setnchannels(6)
                audio.setsampwidth(2)
                audio.setframerate(16000)
                audio.writeframes((1000).to_bytes(2, 'little', signed=True) * (4 * 16000 * 6))

            decoded_lengths = []

            class FakeModel:
                def __init__(self, *args, **kwargs):
                    pass

                def transcribe(self, samples, **kwargs):
                    decoded_lengths.append(len(samples))
                    # Unlink heartbeat right after transcribing so run_worker exits cleanly.
                    heartbeat.unlink(missing_ok=True)
                    words = [SimpleNamespace(start=0.5, end=1.5, word='hello')]
                    return [SimpleNamespace(words=words)], None

            with patch('local_whisper.whisper_model', return_value=FakeModel), \
                 patch.object(live_transcription, 'LiveSpeakers', side_effect=RuntimeError('no speaker models')), \
                 patch.object(live_transcription, 'QUIET_FLUSH_SECONDS', 0.01):
                code = run_worker(root, root)
            self.assertEqual(code, 0)
            self.assertEqual(decoded_lengths, [4 * 16000])
            snapshot = json.loads((private / 'preview.json').read_text(encoding='utf-8'))
            self.assertEqual(len(snapshot['rows']), 1)
            self.assertEqual(snapshot['rows'][0]['text'], 'hello')
            self.assertFalse(snapshot['skipped_preview_audio'])
            self.assertFalse((private / 'window.wav').exists())

    def test_heartbeat_monitor_uses_monotonic_clock_and_survives_wall_clock_jumps(self):
        with tempfile.TemporaryDirectory() as folder:
            heartbeat = Path(folder) / 'heartbeat'
            heartbeat.touch()
            now = [1000.0]
            monitor = HeartbeatMonitor(heartbeat, timeout=30.0, clock=lambda: now[0])
            self.assertTrue(monitor.is_alive())
            # Wall-clock NTP jump: file mtime set 1 hour in the past -> still alive via monotonic clock!
            old_wall = heartbeat.stat().st_mtime - 3600
            os.utime(heartbeat, (old_wall, old_wall))
            now[0] = 1005.0
            self.assertTrue(monitor.is_alive())
            # Advancing monotonic time without heartbeat change expires after timeout.
            now[0] = 1034.9
            self.assertTrue(monitor.is_alive())
            now[0] = 1035.1
            self.assertFalse(monitor.is_alive())
            # Touching heartbeat (even jumping mtime backward again!) resets the monotonic deadline.
            even_older = old_wall - 600
            os.utime(heartbeat, (even_older, even_older))
            self.assertTrue(monitor.is_alive())
            # Sleep/resume grace refreshes deadline only while heartbeat exists.
            now[0] = 1500.0
            self.assertTrue(monitor.reset_grace(now[0]))
            self.assertTrue(monitor.is_alive())
            # Removing heartbeat immediately marks worker dead, even if reset_grace is called.
            heartbeat.unlink()
            self.assertFalse(monitor.is_alive())
            self.assertFalse(monitor.reset_grace(now[0]))

    def test_heartbeat_sleep_resume_race_survives_when_main_loop_wakes_before_watchdog(self):
        with tempfile.TemporaryDirectory() as folder:
            heartbeat = Path(folder) / 'heartbeat'
            heartbeat.touch()
            now = [100.0]
            monitor = HeartbeatMonitor(heartbeat, timeout=30.0, clock=lambda: now[0])
            # Normal 2s watchdog ticks while awake.
            now[0] = 102.0
            self.assertTrue(monitor.is_alive_with_sleep_grace(update_wake=True))
            # System sleeps for 60s (> HEARTBEAT_TIMEOUT); main loop wakes BEFORE watchdog!
            now[0] = 162.0
            self.assertTrue(monitor.is_alive_with_sleep_grace(update_wake=False))
            # Watchdog wakes 1.5s later; grace already granted once.
            now[0] = 163.5
            self.assertTrue(monitor.is_alive_with_sleep_grace(update_wake=True))
            # If parent actually died while asleep (no heartbeat updates), watchdog ticks every 2s
            # and expires cleanly after the 30s grace window.
            for step in range(1, 15):
                now[0] = 163.5 + step * 2.0
                self.assertTrue(monitor.is_alive_with_sleep_grace(update_wake=True))
            now[0] = 192.5  # > 30s since resume at 162.0
            self.assertFalse(monitor.is_alive_with_sleep_grace(update_wake=True))
            self.assertFalse(monitor.is_alive_with_sleep_grace(update_wake=False))
            # If heartbeat is unlinked during a suspend gap, both threads exit immediately.
            now[0] = 300.0
            heartbeat.unlink()
            self.assertFalse(monitor.is_alive_with_sleep_grace(update_wake=False))
            self.assertFalse(monitor.is_alive_with_sleep_grace(update_wake=True))

    def test_stop_terminates_stalled_preview_without_touching_recording(self):
        with tempfile.TemporaryDirectory() as folder:
            session = LiveSession(folder, folder)
            session.private.mkdir()
            (session.private / 'heartbeat').touch()
            (session.private / 'window.wav').write_bytes(b'scratch')
            original = self.make_audio(folder, 10)
            before = original.read_bytes()
            session.process = Mock()
            session.process.poll.return_value = None
            session.process.wait.side_effect = [subprocess.TimeoutExpired('synthetic', 2), 0]
            session.stop()
            session.process.terminate.assert_called_once()
            session.process.kill.assert_called_once()
            self.assertFalse((session.private / 'heartbeat').exists())
            self.assertFalse((session.private / 'window.wav').exists())
            self.assertEqual(original.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
