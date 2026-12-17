import hashlib
import io
import sys
import unittest
import wave
from unittest.mock import patch

import numpy as np
from local_audio import decode_audio, pad_or_trim
from local_whisper import install_audio_adapter


def wav(samples, rate, channels=1, width=2):
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(samples)
    stream.seek(0)
    return stream


class LocalAudioTests(unittest.TestCase):
    def test_pcm_scale_empty_and_stereo_mix_preserve_input(self):
        source = wav(np.array([[-32768, 32767], [16384, 16384]], dtype='<i2').tobytes(), 16000, 2)
        before = hashlib.sha256(source.getvalue()).hexdigest()
        result = decode_audio(source)
        np.testing.assert_allclose(result, [-1 / 65536, .5])
        self.assertEqual(result.dtype, np.float32)
        self.assertEqual(before, hashlib.sha256(source.getvalue()).hexdigest())
        source.seek(0)
        left, right = decode_audio(source, split_stereo=True)
        np.testing.assert_allclose(left, [-1, .5])
        np.testing.assert_allclose(right, [32767 / 32768, .5])
        self.assertEqual(len(decode_audio(wav(b'', 48000))), 0)

    def test_common_headset_rates_keep_duration_and_reject_aliasing(self):
        for rate in (16000, 44100, 48000, 96000):
            t = np.arange(rate) / rate
            low = .5 * np.sin(2 * np.pi * 1000 * t)
            result = decode_audio(wav((low * 32767).astype('<i2').tobytes(), rate))
            self.assertEqual(len(result), 16000)
            reference = .5 * np.sin(2 * np.pi * 1000 * np.arange(16000) / 16000)
            self.assertLess(float(np.sqrt(np.mean((result[100:-100] - reference[100:-100]) ** 2))), .002)
            if rate > 16000:
                high = .5 * np.sin(2 * np.pi * 12000 * t)
                filtered = decode_audio(wav((high * 32767).astype('<i2').tobytes(), rate))
                self.assertLess(float(np.sqrt(np.mean(filtered[100:-100] ** 2))), .005)

    def test_invalid_and_truncated_recordings_fail_instead_of_silent_success(self):
        with self.assertRaises(ValueError):
            decode_audio(wav(b'\x80' * 10, 16000, width=1))
        valid = wav(b'\x00\x00' * 20, 16000).getvalue()
        with self.assertRaises(ValueError):
            decode_audio(io.BytesIO(valid[:-2]))
        with self.assertRaises(ValueError):
            decode_audio(wav(b'', 16000), sampling_rate=0)

    def test_feature_padding_and_trimming_work_on_both_axes(self):
        matrix = np.arange(12).reshape(3, 4)
        np.testing.assert_array_equal(pad_or_trim(matrix, 2), matrix[:, :2])
        padded = pad_or_trim(matrix, 5, axis=0)
        np.testing.assert_array_equal(padded[:3], matrix)
        np.testing.assert_array_equal(padded[3:], np.zeros((2, 4)))

    def test_adapter_never_imports_av_and_refuses_late_registration(self):
        with patch.dict(sys.modules):
            sys.modules.pop('faster_whisper.audio', None)
            before = set(sys.modules)
            install_audio_adapter()
            install_audio_adapter()
            self.assertIs(sys.modules['faster_whisper.audio'].decode_audio, decode_audio)
            self.assertNotIn('av', set(sys.modules) - before)
            sys.modules['faster_whisper.audio'] = object()
            with self.assertRaises(RuntimeError):
                install_audio_adapter()

    def test_multichannel_audio_downmixes_and_split_stereo_requires_two_channels(self):
        for channels in (4, 6, 8):
            with self.subTest(channels=channels):
                frame = [16384 if idx % 2 == 0 else 0 for idx in range(channels)]
                pcm = np.tile(np.array(frame, dtype='<i2'), (1600, 1))
                source = wav(pcm.tobytes(), 16000, channels=channels)
                result = decode_audio(source, sampling_rate=16000)
                self.assertEqual(result.dtype, np.float32)
                self.assertEqual(len(result), 1600)
                np.testing.assert_allclose(result, np.full(1600, 0.25, dtype=np.float32), atol=1e-6)
                source.seek(0)
                with self.assertRaises(ValueError):
                    decode_audio(source, sampling_rate=16000, split_stereo=True)
        # 5.1 surround at 48 kHz resamples cleanly to 16 kHz mono with preserved duration.
        t = np.arange(48000) / 48000
        tone = (0.4 * np.sin(2 * np.pi * 500 * t) * 32767).astype('<i2')
        six_ch = np.repeat(tone[:, None], 6, axis=1)
        resampled = decode_audio(wav(six_ch.tobytes(), 48000, channels=6), sampling_rate=16000)
        self.assertEqual(len(resampled), 16000)
        self.assertEqual(resampled.dtype, np.float32)
        with self.assertRaises(ValueError):
            decode_audio(wav(b'\x00\x00' * 10, 16000, channels=1), split_stereo=True)

    def test_truncated_partial_frame_rejected_by_default_and_recoverable_when_opted_in(self):
        # 6-channel WAV (12 bytes/frame): 10 frames = 120 bytes payload.
        frames = np.full((10, 6), 8192, dtype='<i2')
        raw_wav = wav(frames.tobytes(), 16000, channels=6).getvalue()
        partial = raw_wav[:-5]  # 9 complete frames + 7 trailing partial bytes
        before = hashlib.sha256(partial).hexdigest()
        with self.assertRaises(ValueError):
            decode_audio(io.BytesIO(partial))
        recovered = decode_audio(io.BytesIO(partial), allow_truncated=True)
        self.assertEqual(len(recovered), 9)
        np.testing.assert_allclose(recovered, np.full(9, 0.25, dtype=np.float32), atol=1e-6)
        self.assertEqual(hashlib.sha256(partial).hexdigest(), before)
        # Fewer than 1 complete frame or corrupt header must still fail even when allow_truncated=True.
        with self.assertRaises(ValueError):
            decode_audio(io.BytesIO(raw_wav[:44 + 5]), allow_truncated=True)
        with self.assertRaises((ValueError, wave.Error, EOFError)):
            decode_audio(io.BytesIO(b'RIFF'), allow_truncated=True)

    def test_chunked_decode_keeps_peak_memory_well_below_four_times_raw(self):
        import tempfile
        import tracemalloc
        from pathlib import Path
        from scipy.signal import resample_poly  # Warm import outside memory measurement.
        _ = resample_poly
        # 10 seconds of 48 kHz stereo PCM (~1.92 MB raw); chunked decode avoids holding
        # raw bytes + stereo float32 + mono float32 simultaneously (which peaked at 4.0x).
        raw_samples = np.zeros((480000, 2), dtype='<i2').tobytes()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'stereo.wav'
            path.write_bytes(wav(raw_samples, 48000, channels=2).getvalue())
            raw_size = len(raw_samples)
            tracemalloc.start()
            try:
                decoded = decode_audio(path, sampling_rate=16000)
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
        self.assertEqual(len(decoded), 160000)
        self.assertLess(peak, raw_size * 2.2)
