"""Local draft transcription in an isolated, disposable subprocess.

Reads bounded windows from the recorder's existing WAVs. Never opens a recording
device or changes the canonical audio/transcript. Final transcription remains
the full-audio pass in core.py.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time
import threading
import traceback
import uuid
import wave
from live_speakers import LiveSpeakers, word_speaker

CHUNK_SECONDS = 8.0
CONTEXT_SECONDS = 1.0
MAX_LAG_SECONDS = 32.0
QUIET_FLUSH_SECONDS = 2.0
MIN_FLUSH_SECONDS = 0.2
MAX_VISIBLE_ROWS = 200
HEARTBEAT_TIMEOUT = 30.0
WATCHDOG_INTERVAL = 2.0
WATCHDOG_SLEEP_JUMP = 10.0
SNAPSHOT_REPLACE_ATTEMPTS = 6
SNAPSHOT_RETRY_BASE_DELAY = 0.02


def _analyze_lag(audio, params, cursor):
    """Distinguish padded zero silence from genuine non-zero audio backlog."""
    framerate = params.framerate
    frame_bytes = params.nchannels * params.sampwidth
    start_frame = int(cursor * framerate)
    total_frames = params.nframes
    block_frames = framerate
    zero_block = bytes(block_frames * frame_bytes)
    max_active_frames = int(MAX_LAG_SECONDS * framerate)
    first_nonzero_frame = None
    active_frames = 0
    audio.setpos(start_frame)
    pos = start_frame
    while pos < total_frames:
        want = min(block_frames, total_frames - pos)
        chunk = audio.readframes(want)
        if len(chunk) != want * frame_bytes:
            return None
        is_zero = (chunk == zero_block) if want == block_frames else (chunk == zero_block[:len(chunk)])
        if not is_zero:
            if first_nonzero_frame is None:
                first_nonzero_frame = pos
            active_frames += want
            if active_frames > max_active_frames:
                return first_nonzero_frame, True
        pos += want
    return first_nonzero_frame, False


def read_window(path, cursor, *, flush=False):
    """Read only fully written PCM frames; tolerate a growing/incomplete header.

    Returns (params, bytes, window_start, commit_start, commit_end, skipped).
    The next window includes context but commits words by midpoint only once.
    When flush=True (used after a track becomes quiescent), remaining trailing
    audio shorter than CHUNK_SECONDS + CONTEXT_SECONDS is returned cleanly.
    """
    try:
        with wave.open(str(path), 'rb') as audio:
            params = audio.getparams()
            if params.sampwidth != 2 or params.nchannels < 1 or params.framerate <= 0:
                raise ValueError('Live preview requires 16-bit PCM audio.')
            available = params.nframes / params.framerate
            if available <= cursor:
                return None
            skipped = False
            end = cursor + CHUNK_SECONDS
            last_frame = None
            if available - cursor > MAX_LAG_SECONDS:
                analysis = _analyze_lag(audio, params, cursor)
                if analysis is None:
                    return None
                first_nonzero_frame, exceeds_lag = analysis
                if exceeds_lag:
                    skipped = True
                    cursor = max(cursor, available - CHUNK_SECONDS - CONTEXT_SECONDS)
                    end = cursor + CHUNK_SECONDS
                elif first_nonzero_frame is None:
                    # Pure zero-padded silence: advance cleanly without latching skipped.
                    cursor = max(cursor, available - CHUNK_SECONDS - CONTEXT_SECONDS)
                    end = cursor + CHUNK_SECONDS
                else:
                    first_nonzero = max(cursor, first_nonzero_frame / params.framerate)
                    if first_nonzero_frame > int(cursor * params.framerate):
                        if available >= first_nonzero + CHUNK_SECONDS + CONTEXT_SECONDS:
                            cursor = first_nonzero
                            end = cursor + CHUNK_SECONDS
                        elif flush and available - first_nonzero >= MIN_FLUSH_SECONDS:
                            cursor = first_nonzero
                            end = available
                            last_frame = params.nframes
                        else:
                            # Advance past leading zero-padded silence up to speech start.
                            end = first_nonzero - CONTEXT_SECONDS
                            cursor = max(cursor, end - CHUNK_SECONDS)
                            last_frame = first_nonzero_frame
                    else:
                        # Trailing speech sits at cursor before a long silence gap; preserve it.
                        end = cursor + CHUNK_SECONDS
            elif available < end + CONTEXT_SECONDS:
                if not flush or available - cursor < MIN_FLUSH_SECONDS:
                    return None
                end = available
                last_frame = params.nframes
            start = max(0.0, cursor - CONTEXT_SECONDS)
            first = int(start * params.framerate)
            last = last_frame if last_frame is not None else int((end + CONTEXT_SECONDS) * params.framerate)
            count = last - first
            if count <= 0:
                return None
            audio.setpos(first)
            data = audio.readframes(count)
            if len(data) != count * params.nchannels * params.sampwidth:
                return None
            return params, data, first / params.framerate, cursor, end, skipped
    except (OSError, EOFError, wave.Error):
        return None


def draft_rows(segments, source, window_start, commit_start, commit_end, turns=None):
    rows = []
    for segment in segments:
        words = [word for word in segment.words or []
                 if commit_start <= window_start + (word.start + word.end) / 2 < commit_end]
        previous = None
        for word in words:
            text = word.word.strip()
            if not text:
                continue
            start, end = max(0, window_start + word.start), window_start + word.end
            speaker = 'You' if source == 'microphone' else word_speaker(start, end, turns or [])
            if previous and previous['speaker'] == speaker:
                previous['text'] += ' ' + text
                previous['end'] = end
            else:
                previous = {'start': start, 'end': end, 'speaker': speaker, 'text': text, 'provisional': True}
                rows.append(previous)
    return rows


def write_snapshot(path, state, rows, skipped=False, speakers=None):
    path = Path(path)
    value = {'schema_version': 1, 'state': state, 'skipped_preview_audio': skipped,
             'rows': sorted(rows, key=lambda row: (row['start'], row['speaker']))[-MAX_VISIBLE_ROWS:],
             'speakers': list(speakers or {})}
    temporary = path.with_name(f'.{path.stem}.{uuid.uuid4().hex[:8]}.tmp')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        for attempt in range(SNAPSHOT_REPLACE_ATTEMPTS):
            try:
                temporary.replace(path)
                return
            except OSError:
                if (attempt + 1 >= SNAPSHOT_REPLACE_ATTEMPTS
                        or not temporary.exists() or not path.parent.exists()):
                    raise
                time.sleep(SNAPSHOT_RETRY_BASE_DELAY * (attempt + 1))
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _has_signal(data, threshold=33):
    if not data:
        return False
    import numpy as np
    pcm = np.frombuffer(data, dtype='<i2')
    return bool(pcm.size and (int(pcm.max()) >= threshold or int(pcm.min()) <= -threshold))


def _log_worker_error(log_path):
    details = traceback.format_exc()
    if sys.stderr is not None:
        try:
            sys.stderr.write(details)
            sys.stderr.flush()
            return
        except OSError:
            pass
    try:
        with Path(log_path).open('a', encoding='utf-8') as handle:
            handle.write(details)
    except OSError:
        pass


class HeartbeatMonitor:
    """Track parent heartbeat liveness using monotonic time since last change."""
    def __init__(self, path, timeout=HEARTBEAT_TIMEOUT, clock=time.monotonic):
        self.path = Path(path)
        self.timeout = timeout
        self.clock = clock
        self._lock = threading.Lock()
        self._last_seen = self.clock()
        self._last_wake = self._last_seen
        self._last_sig = self._signature()

    def _signature(self):
        try:
            stat = self.path.stat()
            return (stat.st_mtime_ns, stat.st_size)
        except OSError:
            return None

    def reset_grace(self, now=None):
        with self._lock:
            sig = self._signature()
            if sig is None:
                return False
            stamp = self.clock() if now is None else now
            self._last_sig = sig
            self._last_seen = stamp
            self._last_wake = stamp
            return True

    def is_alive(self):
        with self._lock:
            sig = self._signature()
            if sig is None:
                return False
            now = self.clock()
            if sig != self._last_sig:
                self._last_sig = sig
                self._last_seen = now
                return True
            return now - self._last_seen < self.timeout

    def is_alive_with_sleep_grace(self, *, update_wake=False, max_sleep_jump=WATCHDOG_SLEEP_JUMP):
        with self._lock:
            sig = self._signature()
            if sig is None:
                return False
            now = self.clock()
            if now - self._last_wake > max_sleep_jump:
                # System likely resumed from sleep/hibernation; grant one grace window.
                self._last_sig = sig
                self._last_seen = now
                self._last_wake = now
                return True
            if update_wake:
                self._last_wake = now
            if sig != self._last_sig:
                self._last_sig = sig
                self._last_seen = now
                return True
            return now - self._last_seen < self.timeout


def run_worker(folder, models):
    folder, models = Path(folder), Path(models)
    private = folder / '.live'
    private.mkdir(exist_ok=True)
    snapshot = private / 'preview.json'
    heartbeat = private / 'heartbeat'
    log_path = private / 'worker.log'
    rows, skipped = [], False
    chunk_path = private / 'window.wav'
    monitor = HeartbeatMonitor(heartbeat, timeout=HEARTBEAT_TIMEOUT)
    stop_watchdog = threading.Event()

    def safe_snapshot(state, speakers_snapshot=None):
        try:
            write_snapshot(snapshot, state, rows, skipped, speakers_snapshot)
        except OSError:
            _log_worker_error(log_path)

    def watchdog():
        while not stop_watchdog.wait(WATCHDOG_INTERVAL):
            if not monitor.is_alive_with_sleep_grace(update_wake=True):
                os._exit(2)  # Parent disappeared; do not leave native inference running.

    threading.Thread(target=watchdog, daemon=True).start()
    try:
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
        safe_snapshot('Loading local live model…')
        from local_whisper import whisper_model
        WhisperModel = whisper_model()
        model = WhisperModel(str(models / 'whisper'), device='cpu', compute_type='int8',
                             cpu_threads=2, num_workers=1, local_files_only=True)
        speakers = None
        speaker_failed = False
        try:
            speakers = LiveSpeakers(models)
        except Exception:
            speaker_failed = True
        cursors = {'microphone': 0.0, 'meeting': 0.0}
        track_progress = {}
        safe_snapshot('Listening — draft updates arrive in short batches.')
        while monitor.is_alive_with_sleep_grace(update_wake=False):
            worked = False
            for source in cursors:
                wav_path = folder / (source + '.wav')
                now = time.monotonic()
                quiescent = False
                try:
                    size = wav_path.stat().st_size
                except OSError:
                    size = None
                if size is not None:
                    previous = track_progress.get(source)
                    if previous is None or previous[0] != size:
                        track_progress[source] = (size, now)
                    elif now - previous[1] >= QUIET_FLUSH_SECONDS:
                        quiescent = True
                window = read_window(wav_path, cursors[source], flush=quiescent)
                if window is None:
                    continue
                worked = True
                params, data, start, commit_start, end, gap = window
                # Silence bypass: avoid running ASR on genuinely empty tracks.
                if _has_signal(data):
                    with wave.open(str(chunk_path), 'wb') as audio:
                        audio.setnchannels(params.nchannels)
                        audio.setsampwidth(params.sampwidth)
                        audio.setframerate(params.framerate)
                        audio.writeframes(data)
                    from local_audio import decode_audio
                    samples = decode_audio(str(chunk_path), sampling_rate=16000)
                    turns = []
                    if source == 'meeting' and speakers is not None and not speaker_failed:
                        try:
                            turns = speakers.turns(samples, start, commit_start, end)
                            from core import save_json
                            save_json(private / 'speakers.json', speakers.bank.snapshot())
                        except Exception:
                            speaker_failed = True
                    segments, _ = model.transcribe(samples, language='en', beam_size=1,
                        word_timestamps=True, vad_filter=True, condition_on_previous_text=False)
                    additions = draft_rows(segments, source, start, commit_start, end, turns)
                else:
                    additions = []
                cursors[source] = end
                skipped = skipped or gap
                if additions:
                    with (folder / 'draft-transcript.jsonl').open('a', encoding='utf-8') as history:
                        for row in additions:
                            history.write(json.dumps(row, ensure_ascii=False) + '\n')
                    rows = sorted(rows + additions, key=lambda row: (row['start'], row['speaker']))[-MAX_VISIBLE_ROWS:]
                state = ('Live speaker detection unavailable. Text preview and recording continue.' if speaker_failed else
                         'Live speaker matches are provisional. Type names beside the draft.')
                if skipped:
                    state += ' Some preview audio skipped to catch up; final processing uses all audio.'
                safe_snapshot(state, speakers.bank.snapshot() if speakers else {})
            if not worked:
                time.sleep(.5)
    except Exception:
        _log_worker_error(log_path)
        # Keep runtime exceptions and personal paths out of the visible preview.
        safe_snapshot('Live preview unavailable. Recording continues; transcribe after the meeting.')
        return 1
    finally:
        stop_watchdog.set()
        try:
            chunk_path.unlink(missing_ok=True)
        except OSError:
            pass
    return 0


class LiveSession:
    def __init__(self, folder, models):
        self.folder, self.models = Path(folder), Path(models)
        self.private = self.folder / '.live'
        self.process = None
        self.next_poll = 0.0
        self.last_snapshot = None
        self.exit_reported = False

    def start(self):
        self.private.mkdir(exist_ok=True)
        (self.private / 'heartbeat').touch()
        command = [sys.executable]
        if not getattr(sys, 'frozen', False):
            command.append(str(Path(__file__).with_name('app.py')))
        command += ['--live-worker', str(self.folder), str(self.models)]
        with (self.private / 'worker.log').open('ab') as log_file:
            self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=log_file,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)

    def poll(self):
        if time.monotonic() < self.next_poll:
            return None
        self.next_poll = time.monotonic() + 1
        try:
            (self.private / 'heartbeat').touch()
        except OSError:
            pass
        path = self.private / 'preview.json'
        try:
            stat = path.stat()
            signature = (stat.st_mtime_ns, stat.st_size)
            if signature != self.last_snapshot and stat.st_size < 2 * 1024 * 1024:
                value = json.loads(path.read_text(encoding='utf-8'))
                if value.get('schema_version') != 1 or not isinstance(value.get('rows'), list):
                    raise ValueError('Invalid live snapshot')
                self.last_snapshot = signature
                return value
        except (OSError, ValueError):
            pass
        if self.process is not None and self.process.poll() is not None and not self.exit_reported:
            self.exit_reported = True
            return {'state': 'Live preview stopped. Recording continues; final transcription is still available.', 'rows': None}
        return None

    def stop(self):
        (self.private / 'heartbeat').unlink(missing_ok=True)
        process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        (self.private / 'window.wav').unlink(missing_ok=True)
