"""Decode MeetingScribe's PCM WAV recordings without PyAV or FFmpeg."""
from math import gcd
from pathlib import Path
import wave

import numpy as np


def _stream_max_bytes(input_file):
    if isinstance(input_file, (str, Path)):
        try:
            return Path(input_file).stat().st_size
        except OSError:
            return None
    if hasattr(input_file, 'seek') and hasattr(input_file, 'tell'):
        try:
            position = input_file.tell()
            input_file.seek(0, 2)
            end = input_file.tell()
            input_file.seek(position)
            return max(0, end - position)
        except OSError:
            return None
    return None


def decode_audio(input_file, sampling_rate=16000, split_stereo=False, *, allow_truncated=False):
    """Read signed 16-bit PCM WAV audio, retaining duration and channel order."""
    if not isinstance(sampling_rate, int) or sampling_rate <= 0:
        raise ValueError('The target sample rate must be a positive integer.')
    is_path = isinstance(input_file, (str, Path))
    max_bytes = None if is_path else _stream_max_bytes(input_file)
    source = str(input_file) if is_path else input_file
    with wave.open(source, 'rb') as recording:
        if is_path:
            max_bytes = _stream_max_bytes(input_file)
        channels = recording.getnchannels()
        rate = recording.getframerate()
        if recording.getsampwidth() != 2 or channels < 1 or rate <= 0:
            raise ValueError('MeetingScribe requires 16-bit PCM WAV audio.')
        if split_stereo and channels != 2:
            raise ValueError('Separate left/right output requires a stereo recording.')
        nframes = recording.getnframes()
        frame_size = channels * 2
        expected = nframes * frame_size
        if not allow_truncated and max_bytes is not None and expected > max_bytes:
            raise ValueError('The WAV recording is truncated; retain it for recovery.')
        if nframes == 0:
            pcm = np.empty((0, 2), dtype=np.float32) if split_stereo else np.empty(0, dtype=np.float32)
        else:
            chunk_frames = max(rate, 65536)
            alloc_frames = min(nframes, max_bytes // frame_size) if max_bytes is not None else None
            out = (np.empty((alloc_frames, 2), dtype=np.float32) if split_stereo
                   else np.empty(alloc_frames, dtype=np.float32)) if alloc_frames is not None else None
            chunks = [] if out is None else None
            offset = 0
            total_bytes = 0
            remainder = b''
            while total_bytes < expected:
                remaining_frames = (expected - total_bytes + frame_size - 1) // frame_size
                raw = recording.readframes(min(chunk_frames, remaining_frames))
                if not raw:
                    break
                total_bytes += len(raw)
                buf = remainder + raw if remainder else raw
                usable = (len(buf) // frame_size) * frame_size
                remainder = buf[usable:]
                if not usable:
                    continue
                if channels == 1:
                    block = np.frombuffer(buf[:usable], dtype='<i2').astype(np.float32)
                    block /= 32768.0
                else:
                    block = np.frombuffer(buf[:usable], dtype='<i2').reshape(-1, channels).astype(np.float32)
                    block /= 32768.0
                    if not split_stereo:
                        block = block.mean(axis=1)
                got = len(block)
                if out is not None:
                    out[offset:offset + got] = block
                else:
                    chunks.append(block)
                offset += got
            if not allow_truncated and (total_bytes != expected or remainder):
                raise ValueError('The WAV recording is truncated; retain it for recovery.')
            if offset == 0:
                raise ValueError('The WAV recording is truncated; retain it for recovery.')
            if out is not None:
                pcm = out[:offset]
            else:
                pcm = np.concatenate(chunks, axis=0)
    if len(pcm) and rate != sampling_rate:
        from scipy.signal import resample_poly
        factor = gcd(rate, sampling_rate)
        pcm = resample_poly(pcm, sampling_rate // factor, rate // factor, axis=0)
    pcm = np.ascontiguousarray(pcm, dtype=np.float32)
    if split_stereo:
        return pcm[:, 0].copy(), pcm[:, 1].copy()
    return pcm


def pad_or_trim(array, length=3000, *, axis=-1):
    """Compatibility helper for faster-whisper's feature tensors."""
    if array.shape[axis] > length:
        selection = [slice(None)] * array.ndim
        selection[axis] = slice(0, length)
        return array[tuple(selection)]
    if array.shape[axis] < length:
        padding = [(0, 0)] * array.ndim
        padding[axis] = (0, length - array.shape[axis])
        return np.pad(array, padding)
    return array
