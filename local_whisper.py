"""WAV-only audio adapter for the pinned faster-whisper 1.2.1 interface.

Register before importing faster_whisper: its default audio module eagerly loads
PyAV even when transcribe receives an ndarray. No upstream files are modified.
"""
import sys
from types import ModuleType


def install_audio_adapter():
    from local_audio import decode_audio, pad_or_trim
    name = 'faster_whisper.audio'
    existing = sys.modules.get(name)
    if existing is not None:
        if getattr(existing, '_meetingscribe_pcm', False):
            return
        raise RuntimeError('The WAV adapter must load before faster-whisper.')
    audio = ModuleType(name)
    audio.__doc__ = 'MeetingScribe PCM WAV audio adapter (no FFmpeg).'
    audio.decode_audio = decode_audio
    audio.pad_or_trim = pad_or_trim
    audio._meetingscribe_pcm = True
    sys.modules[name] = audio


def whisper_model():
    install_audio_adapter()
    from faster_whisper import WhisperModel
    return WhisperModel
