from pathlib import Path
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
import queue
import threading
import time
from unittest.mock import Mock, patch
import wave

from capture import get_devices, open_input, resolve_device, Recorder, TimelineWriter
from error_report import save_processing_error
from live_transcription import read_window


class RecoveryTests(unittest.TestCase):
    def recorder(self, folder):
        device = dict(defaultSampleRate=48000, maxInputChannels=2)
        return Recorder(folder, device, device)

    def test_full_queue_and_stalled_writer_have_bounded_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            recorder = self.recorder(folder)
            recorder.STOP_TIMEOUT = .05
            recorder.audio = Mock()
            audio = recorder.audio
            stream = recorder.streams['meeting'] = Mock()
            messages = recorder.queues['meeting'] = queue.Queue(maxsize=1)
            messages.put('full')
            release = threading.Event()
            thread = recorder.threads['meeting'] = threading.Thread(target=release.wait, daemon=True)
            thread.start()
            try:
                started = time.monotonic()
                recorder.stop()
                self.assertLess(time.monotonic() - started, .5)
                self.assertTrue(recorder.incomplete)
                self.assertTrue(any('did not finish' in w for w in recorder.warnings))
                audio.terminate.assert_called_once()
                stream.close.assert_called_once()
            finally:
                release.set()
                thread.join(1)

    def test_each_track_and_runtime_clean_up_after_finalize_or_stream_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            recorder = self.recorder(folder)
            recorder.audio = Mock()
            audio = recorder.audio
            stream = recorder.streams['microphone'] = Mock()
            stream.stop_stream.side_effect = OSError('device removed')
            for source in ('microphone', 'meeting'):
                recorder.queues[source] = queue.Queue()
                recorder.threads[source] = threading.Thread(target=lambda: None)
                recorder.writers[source] = Mock()
            recorder.writers['microphone'].close.side_effect = OSError('disk full')
            recorder.stop()
            self.assertTrue(recorder.incomplete)
            stream.close.assert_called_once()
            recorder.writers['meeting'].close.assert_called_once()
            audio.terminate.assert_called_once()

    def test_wav_handle_closes_even_when_padding_fails(self):
        writer = TimelineWriter.__new__(TimelineWriter)
        writer.rate, writer.frames = 16000, 0
        writer.file = Mock()
        writer.silence = Mock(side_effect=OSError('disk full'))
        with self.assertRaises(OSError):
            writer.close(1)
        writer.file.close.assert_called_once()

    def test_timeline_writer_batches_header_patches_and_stays_live_readable(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'meeting.wav'
            rate, channels = 16000, 2
            writer = TimelineWriter(path, rate, channels)
            original_patch = writer.file._patchheader
            patch_calls = {'count': 0}

            def count_patch():
                patch_calls['count'] += 1
                return original_patch()

            writer.file._patchheader = count_patch
            silence_buffer_id = id(writer._silence_block)
            chunk_frames = 640  # 40ms callbacks, 25/sec
            chunk = b'\x10\x00' * (chunk_frames * channels)
            for i in range(250):  # 10.0 seconds across 250 callbacks
                writer.write(i * (chunk_frames / rate), chunk)
            # Periodic patching avoids per-chunk seek/patch storms (<= 25 vs 250).
            self.assertLessEqual(patch_calls['count'], 25)
            # Live transcription can read the open WAV without waiting for close().
            window = read_window(path, 0)
            self.assertIsNotNone(window)
            self.assertEqual(window[3:5], (0.0, 8.0))
            # A 30-second silence gap + next chunk patches the header only once, reusing buffer.
            before_gap_patches = patch_calls['count']
            writer.write(40.0, chunk)
            self.assertEqual(patch_calls['count'] - before_gap_patches, 1)
            self.assertEqual(id(writer._silence_block), silence_buffer_id)
            writer.close(41.0)
            with wave.open(str(path), 'rb') as audio:
                self.assertEqual(audio.getnframes(), 41 * rate)

    def test_idle_writer_flushes_trailing_short_utterance_for_live_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'tail.wav'
            rate, channels = 16000, 1
            writer = TimelineWriter(path, rate, channels)
            original_patch = writer.file._patchheader
            patches = {'count': 0}

            def count_patch():
                patches['count'] += 1
                return original_patch()

            writer.file._patchheader = count_patch
            try:
                # 1.0s triggers initial patch; trailing 0.2s (< 0.5s) remains unpatched until flush_header().
                writer.write(0.0, b'\x10\x00' * rate)
                before_tail = patches['count']
                writer.write(1.0, b'\x20\x00' * int(0.2 * rate))
                self.assertEqual(patches['count'], before_tail)
                with wave.open(str(path), 'rb') as audio:
                    self.assertEqual(audio.getnframes(), rate)
                writer.flush_header()
                self.assertEqual(patches['count'], before_tail + 1)
                with wave.open(str(path), 'rb') as audio:
                    self.assertEqual(audio.getnframes(), int(1.2 * rate))
                # Calling flush_header() again with no new frames is a zero-patch no-op.
                writer.flush_header()
                self.assertEqual(patches['count'], before_tail + 1)
            finally:
                writer.close(1.2)

            # End-to-end via Recorder.start() worker thread (mocked PyAudio):
            # a short < 0.5s utterance followed by loopback silence flushes on queue.Empty.
            mic_dev = dict(index=1, hostApi=2, name='Mic', isLoopbackDevice=False,
                           maxInputChannels=1, defaultSampleRate=16000)
            out_dev = dict(index=2, hostApi=2, name='Loopback', isLoopbackDevice=True,
                           maxInputChannels=1, defaultSampleRate=16000)
            callbacks = {}

            class FakeStream:
                def start_stream(self):
                    pass
                def stop_stream(self):
                    pass
                def close(self):
                    pass
                def is_active(self):
                    return True

            class FakePyAudio:
                def get_host_api_info_by_type(self, api):
                    return {'index': 2}
                def get_device_info_generator(self):
                    return iter([mic_dev, out_dev])
                def open(self, **kwargs):
                    callbacks[kwargs['input_device_index']] = kwargs['stream_callback']
                    return FakeStream()
                def terminate(self):
                    pass

            fake_pa = SimpleNamespace(PyAudio=FakePyAudio, paWASAPI=13, paInt16=8,
                                      paContinue=0, paComplete=1, paAbort=2)
            recorder = Recorder(folder, mic_dev, out_dev)
            with patch.dict(sys.modules, {'pyaudiowpatch': fake_pa}):
                recorder.start()
            try:
                # Deliver a 0.3s (< 0.5s HEADER_PATCH_SECONDS) remote utterance, then go silent.
                frames_300ms = int(0.3 * 16000)
                callbacks[2](b'\x40\x00' * frames_300ms, frames_300ms, {}, 0)
                meeting_wav = Path(folder) / 'meeting.wav'
                deadline = time.monotonic() + 2.0
                window = None
                while time.monotonic() < deadline:
                    window = read_window(meeting_wav, 0, flush=True)
                    if window is not None:
                        break
                    time.sleep(0.05)
                self.assertIsNotNone(window)
                self.assertGreaterEqual(window[4], 0.3)
            finally:
                recorder.stop()

    def test_recorder_warnings_snapshot_is_thread_safe_under_concurrent_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            recorder = self.recorder(folder)
            stop = threading.Event()
            failures = []

            def writer_loop(prefix):
                for i in range(400):
                    recorder.add_warning(f'{prefix}-{i}')

            threads = [threading.Thread(target=writer_loop, args=(f't{n}',)) for n in range(3)]
            for t in threads:
                t.start()
            try:
                while any(t.is_alive() for t in threads):
                    try:
                        snap = sorted(recorder.warnings)
                        self.assertIsInstance(snap, list)
                    except Exception as exc:
                        failures.append(exc)
                        break
            finally:
                stop.set()
                for t in threads:
                    t.join(5)
            self.assertEqual(failures, [])
            snapshot = recorder.warnings
            self.assertEqual(len(snapshot), 1200)
            snapshot.clear()
            # Mutating returned snapshot does not alter Recorder's internal warnings.
            self.assertEqual(len(recorder.warnings), 1200)

    def test_error_details_saved_without_changing_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / 'meeting.wav'
            audio.write_bytes(b'preserved')
            try:
                raise RuntimeError('synthetic failure')
            except RuntimeError as exc:
                result = save_processing_error(folder, exc)
            self.assertIn('synthetic failure', json.loads(result.read_text())['traceback'])
            self.assertEqual(audio.read_bytes(), b'preserved')
            self.assertIsNone(save_processing_error(audio, RuntimeError('unwritable')))

    def test_device_index_is_resolved_again_and_ambiguity_rejected(self):
        audio = Mock()
        selected = dict(name='Synthetic', index=1, isLoopbackDevice=True)
        current = dict(selected, index=7, hostApi=2, maxInputChannels=2)
        audio.get_device_info_generator.return_value = [current]
        self.assertEqual(resolve_device(audio, selected, 2)['index'], 7)
        audio.get_device_info_generator.return_value = [current, dict(current, index=8)]
        with self.assertRaises(RuntimeError):
            resolve_device(audio, selected, 2)

    def test_duplicate_device_names_disambiguate_and_resolve_while_unique_names_stay_unchanged(self):
        devices_initial = [
            dict(index=1, hostApi=2, name='USB Mic', isLoopbackDevice=False, maxInputChannels=1, defaultSampleRate=48000),
            dict(index=5, hostApi=2, name='DELL U2723QE [Loopback]', isLoopbackDevice=True, maxInputChannels=2, defaultSampleRate=48000),
            dict(index=9, hostApi=2, name='DELL U2723QE [Loopback]', isLoopbackDevice=True, maxInputChannels=2, defaultSampleRate=48000),
            dict(index=10, hostApi=2, name='Headset [Loopback]', isLoopbackDevice=True, maxInputChannels=2, defaultSampleRate=48000),
        ]

        def make_fake_pa(items):
            class FakePyAudio:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def get_host_api_info_by_type(self, api):
                    return {'index': 2}

                def get_device_info_generator(self):
                    return iter(items)

            return SimpleNamespace(PyAudio=FakePyAudio, paWASAPI=13)

        with patch.dict(sys.modules, {'pyaudiowpatch': make_fake_pa(devices_initial)}):
            mics, outputs = get_devices()

        self.assertEqual([d['name'] for d in mics], ['USB Mic'])
        self.assertNotIn('raw_name', mics[0])
        self.assertEqual(
            [d['name'] for d in outputs],
            ['DELL U2723QE [Loopback] (#1)', 'DELL U2723QE [Loopback] (#2)', 'Headset [Loopback]'],
        )
        self.assertNotIn('raw_name', outputs[2])

        # Even if session-local indices shift later, disambiguated selections resolve cleanly.
        shifted = [
            dict(devices_initial[0], index=3),
            dict(devices_initial[1], index=11),
            dict(devices_initial[2], index=14),
            dict(devices_initial[3], index=15),
        ]
        audio = Mock()
        audio.get_device_info_generator.side_effect = lambda: iter(shifted)
        self.assertEqual(resolve_device(audio, outputs[0], 2)['index'], 11)
        self.assertEqual(resolve_device(audio, outputs[1], 2)['index'], 14)
        self.assertEqual(resolve_device(audio, outputs[2], 2)['index'], 15)

        # Literal collision with an existing '(#1)' suffix stays collision-free.
        colliding = [
            dict(index=1, hostApi=2, name='Dock', isLoopbackDevice=True, maxInputChannels=2),
            dict(index=2, hostApi=2, name='Dock', isLoopbackDevice=True, maxInputChannels=2),
            dict(index=3, hostApi=2, name='Dock (#1)', isLoopbackDevice=True, maxInputChannels=2),
        ]
        audio.get_device_info_generator.side_effect = lambda: iter(colliding)
        with patch.dict(sys.modules, {'pyaudiowpatch': make_fake_pa(colliding)}):
            _, dup_outputs = get_devices()
        names = [d['name'] for d in dup_outputs]
        self.assertEqual(len(names), len(set(names)))
        for item in dup_outputs:
            self.assertEqual(resolve_device(audio, item, 2)['index'], item['index'])

    def test_channel_fallback_only_for_channel_error(self):
        audio, pa = Mock(), Mock(paInt16=8)
        device = dict(name='Synthetic', maxInputChannels=2, defaultSampleRate=48000, index=7)
        audio.open.side_effect = [OSError(-9998, 'Invalid channels'), 'stream']
        self.assertEqual(open_input(audio, pa, device, None), ('stream', 1))
        audio.open.reset_mock()
        audio.open.side_effect = OSError(-9999, 'Other failure')
        with self.assertRaises(RuntimeError):
            open_input(audio, pa, device, None)
        self.assertEqual(audio.open.call_count, 1)
