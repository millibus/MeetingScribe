"""Two independent WASAPI tracks, written continuously with elapsed-time padding."""
from __future__ import annotations
from array import array
import math
import queue
import threading
import time
import wave
from pathlib import Path


class TimelineWriter:
    """Keep source silence/gaps in the shared meeting timeline, not compressed away."""
    HEADER_PATCH_SECONDS = 0.5

    def __init__(self, path, rate, channels):
        self.rate, self.channels, self.frames = rate, channels, 0
        self.file = wave.open(str(path), 'wb')
        self.file.setnchannels(channels)
        self.file.setsampwidth(2)
        self.file.setframerate(rate)
        self._silence_block = bytes(rate * channels * 2)
        self._header_frames = 0
        self._last_patch = time.monotonic()

    def _patch_header(self):
        self.file.writeframes(b'')
        raw = getattr(self.file, '_file', None)
        if raw is not None and hasattr(raw, 'flush'):
            raw.flush()
        self._header_frames = self.frames
        self._last_patch = time.monotonic()

    def flush_header(self):
        if self.frames != getattr(self, '_header_frames', 0):
            self._patch_header()

    def silence(self, frames, *, flush=True):
        if frames <= 0:
            return
        frame_bytes = self.channels * 2
        block_bytes = getattr(self, '_silence_block', None)
        if not block_bytes or len(block_bytes) != self.rate * frame_bytes:
            block_bytes = bytes(self.rate * frame_bytes)
            self._silence_block = block_bytes
        remaining = frames
        while remaining > 0:
            block = min(remaining, self.rate)
            chunk = block_bytes if block == self.rate else memoryview(block_bytes)[:block * frame_bytes]
            self.file.writeframesraw(chunk)
            self.frames += block
            remaining -= block
        if flush:
            self._patch_header()

    def write(self, start, data):
        target = max(0, round(start * self.rate))
        if target - self.frames > self.rate * .05 or not self.frames:
            self.silence(max(0, target - self.frames), flush=False)
        elif self.frames - target > self.rate * .05:
            data = data[min(len(data), (self.frames - target) * self.channels * 2):]
        if data:
            self.file.writeframesraw(data)
            self.frames += len(data) // (self.channels * 2)
        patch_frames = max(1, int(self.rate * self.HEADER_PATCH_SECONDS))
        now = time.monotonic()
        if (self.frames - getattr(self, '_header_frames', 0) >= patch_frames
                or now - getattr(self, '_last_patch', 0.0) >= self.HEADER_PATCH_SECONDS):
            self._patch_header()

    def close(self, duration):
        try:
            self.silence(max(0, round(duration * self.rate) - self.frames))
        finally:
            self.file.close()


def _disambiguate_devices(devices):
    """Give duplicate (hostApi, name, isLoopbackDevice) entries distinct stable labels."""
    groups = {}
    for position, device in enumerate(devices):
        key = (device.get('hostApi'), device['name'], bool(device.get('isLoopbackDevice')))
        groups.setdefault(key, []).append((position, device))
    result = [dict(device) for device in devices]
    used = {}
    for key in groups:
        scope = (key[0], key[2])
        used.setdefault(scope, set()).add(key[1])
    for key, items in groups.items():
        if len(items) < 2:
            continue
        scope = (key[0], key[2])
        raw_name = key[1]
        ordered = sorted(items, key=lambda pair: (pair[1].get('index', pair[0]), pair[0]))
        suffix = 1
        for position, _ in ordered:
            candidate = f'{raw_name} (#{suffix})'
            while candidate in used[scope]:
                suffix += 1
                candidate = f'{raw_name} (#{suffix})'
            used[scope].add(candidate)
            suffix += 1
            result[position]['raw_name'] = raw_name
            result[position]['name'] = candidate
    return result


def get_devices():
    import pyaudiowpatch as pa
    with pa.PyAudio() as audio:
        host = audio.get_host_api_info_by_type(pa.paWASAPI)
        devices = _disambiguate_devices([
            dict(d) for d in audio.get_device_info_generator()
            if d['hostApi'] == host['index'] and d['maxInputChannels'] > 0
        ])
        return ([d for d in devices if not d.get('isLoopbackDevice')],
                [d for d in devices if d.get('isLoopbackDevice')])


def resolve_device(audio, selected, host):
    """Indices are session-local and can change when Bluetooth reconnects."""
    candidates = _disambiguate_devices([
        dict(d) for d in audio.get_device_info_generator()
        if d['hostApi'] == host and d['maxInputChannels'] > 0
    ])
    matches = [d for d in candidates
               if d['name'] == selected['name']
               and bool(d.get('isLoopbackDevice')) == bool(selected.get('isLoopbackDevice'))]
    if len(matches) != 1:
        raise RuntimeError(f"Cannot uniquely find {selected['name']}. Refresh devices and select it again.")
    return matches[0]


def open_input(audio, pa, device, callback):
    """Try actual stream creation: WASAPI format probes can report false positives."""
    native = int(device['maxInputChannels'])
    candidates = list(dict.fromkeys([native, 1, 2]))
    last_error = None
    for channels in candidates:
        if channels < 1 or channels > native:
            continue
        try:
            stream = audio.open(format=pa.paInt16, channels=channels,
                rate=int(device['defaultSampleRate']), input=True,
                input_device_index=int(device['index']), frames_per_buffer=2048,
                stream_callback=callback, start=False)
            return stream, channels
        except OSError as exc:
            last_error = exc
            if getattr(exc, 'errno', None) != -9998 and -9998 not in exc.args:
                break
    raise RuntimeError(f"Cannot open {device['name']} at {int(device['defaultSampleRate'])} Hz: "
                       f"{last_error}. Reconnect the headset, join Teams, then refresh devices.") from last_error


class Recorder:
    STOP_TIMEOUT = 10.0
    def __init__(self, folder, mic, meeting):
        self.folder = Path(folder)
        self.devices = {'microphone': mic, 'meeting': meeting}
        self.streams, self.threads, self.queues, self.writers = {}, {}, {}, {}
        self.levels = {'microphone': 0., 'meeting': 0.}
        self.last_signal = {'microphone': 0., 'meeting': 0.}
        self.last_callback = {'microphone': 0., 'meeting': 0.}
        self.errors = queue.Queue()
        self._warnings_lock = threading.Lock()
        self._warnings = set()
        self.epoch = 0.
        self.stopping = False
        self.stop_duration = None
        self.incomplete = False
        self.audio = None
        self.max_duration = min(3 * 3600, *[
            (2**32 - 1024**2) / (int(d['defaultSampleRate']) * max(1, min(2, int(d['maxInputChannels']))) * 2)
            for d in self.devices.values()])

    def add_warning(self, message):
        with self._warnings_lock:
            self._warnings.add(message)

    @property
    def warnings(self):
        with self._warnings_lock:
            return set(self._warnings)

    @warnings.setter
    def warnings(self, value):
        with self._warnings_lock:
            self._warnings = set(value)

    def start(self):
        import pyaudiowpatch as pa
        self.audio = pa.PyAudio()
        self.epoch = time.monotonic()
        try:
            host = self.audio.get_host_api_info_by_type(pa.paWASAPI)['index']
            for source, selected in self.devices.items():
                device = resolve_device(self.audio, selected, host)
                rate = int(device['defaultSampleRate'])
                q = self.queues[source] = queue.Queue(maxsize=256)
                def worker(src=source, messages=q):
                    try:
                        while True:
                            try:
                                item = messages.get(timeout=.2)
                            except queue.Empty:
                                if self.stop_duration is not None:
                                    break
                                writer = self.writers.get(src)
                                if writer is not None and callable(getattr(writer, 'flush_header', None)):
                                    writer.flush_header()
                                continue
                            if item is None:
                                break
                            self.writers[src].write(*item)
                    except Exception as exc:
                        self.incomplete = True
                        self.errors.put(f'{src} could not be saved: {exc}')
                        self.add_warning(f'{src}: recording could not be fully saved; retain the audio for recovery.')
                    finally:
                        duration = self.stop_duration
                        if duration is None:
                            duration = max(0, time.monotonic() - self.epoch)
                        try:
                            self.writers[src].close(duration)
                        except Exception as exc:
                            self.incomplete = True
                            self.add_warning(f'{src}: audio finalization failed: {exc}')
                thread = threading.Thread(target=worker, daemon=True)
                self.threads[source] = thread
                def callback(data, count, timing, status, src=source, sr=rate, messages=q):
                    if self.stopping:
                        return (None, pa.paComplete)
                    try:
                        now = time.monotonic()
                        self.last_callback[src] = now
                        age = timing.get('current_time', 0) - timing.get('input_buffer_adc_time', 0)
                        if not 0 <= age < 5:
                            age = count / sr
                        start = now - self.epoch - age
                        if status:
                            self.add_warning(f'{src}: audio buffer discontinuity; some audio may be missing.')
                        samples = array('h', data)
                        rms = math.sqrt(sum(x*x for x in samples) / max(1, len(samples))) / 32768
                        self.levels[src] = min(1., rms * 5)
                        if rms > .002:
                            self.last_signal[src] = now
                        messages.put_nowait((start, data))
                    except queue.Full:
                        self.errors.put(f'{src}: disk writing fell behind. Recording stopped to prevent silent loss.')
                        return (None, pa.paAbort)
                    except Exception as exc:
                        self.errors.put(f'{src}: {exc}')
                        return (None, pa.paAbort)
                    return (None, pa.paContinue)
                stream, channels = open_input(self.audio, pa, device, callback)
                self.streams[source] = stream
                self.writers[source] = TimelineWriter(self.folder / f'{source}.wav', rate, channels)
                self.max_duration = min(self.max_duration,
                    (2**32 - 1024**2) / (rate * channels * 2))
                thread.start()
            for stream in self.streams.values():
                stream.start_stream()
        except Exception:
            self.stop()
            raise

    def health(self):
        if not self.errors.empty():
            return self.errors.get_nowait()
        for source, stream in self.streams.items():
            try:
                if not stream.is_active():
                    return f'{source} disconnected or stopped. Reconnect the headset and refresh devices.'
            except Exception as exc:
                return f'{source}: {exc}'
        return None

    def stop(self):
        self.stopping = True
        duration = (self.stop_duration if self.stop_duration is not None else
                    max(0, time.monotonic() - self.epoch) if self.epoch else 0)
        for stream in self.streams.values():
            try:
                stream.stop_stream()
            except Exception as exc:
                self.add_warning(f'Audio device stopped unexpectedly: {exc}')
            finally:
                try:
                    stream.close()
                except Exception as exc:
                    self.add_warning(f'Audio device cleanup failed: {exc}')
        self.stop_duration = duration
        deadline = time.monotonic() + self.STOP_TIMEOUT
        for source in self.queues:
            thread = self.threads[source]
            if thread.ident is not None:
                thread.join(timeout=max(0, deadline - time.monotonic()))
            if thread.is_alive():
                self.incomplete = True
                self.add_warning(f'{source}: disk writer did not finish; audio file may be incomplete.')
                continue
            if thread.ident is None and source in self.writers:
                try:
                    self.writers[source].close(duration)
                except Exception as exc:
                    self.incomplete = True
                    self.add_warning(f'{source}: audio finalization failed: {exc}')
        if self.audio:
            try:
                self.audio.terminate()
            except Exception as exc:
                self.add_warning(f'Audio runtime cleanup failed: {exc}')
            self.audio = None
        self.streams.clear()
        return duration
