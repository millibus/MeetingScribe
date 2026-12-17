"""Offline transcript processing and exports. No network access in this module."""
from __future__ import annotations
import errno
import json
import math
import os
import re
import shutil
import sys
import time
import uuid
from pathlib import Path

RESOURCE_ROOT = Path(__file__).resolve().parent
ROOT = Path(sys.executable).parent if getattr(sys, 'frozen', False) else RESOURCE_ROOT
MODELS = ROOT / 'models'
DATA_ROOT = (Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local'))) / 'MeetingScribe'
             if getattr(sys, 'frozen', False) else ROOT)
TRANSCRIPT_NOTE = 'Generated locally. Speaker labels and wording may need correction.'
_XML_ILLEGAL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')
_REPLACE_ATTEMPTS = 6
_REPLACE_DELAY = 0.02


def default_meetings_folder():
    if not getattr(sys, 'frozen', False):
        return ROOT / 'Meetings'
    return DATA_ROOT / 'Meetings'


def _unlink_quietly(path):
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _replace_with_retry(temp, path, attempts=_REPLACE_ATTEMPTS, delay=_REPLACE_DELAY):
    for attempt in range(attempts):
        try:
            temp.replace(path)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay * (attempt + 1))


def _xml_safe(value):
    if value is None:
        return ''
    return _XML_ILLEGAL.sub('', str(value))


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, indent=2, ensure_ascii=False)
    temp = path.with_name(f'{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp')
    try:
        temp.write_text(payload, encoding='utf-8')
        _replace_with_retry(temp, path)
    except BaseException:
        _unlink_quietly(temp)
        raise


def timestamp(seconds):
    s = max(0, int(seconds))
    return f'{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}'


def _merge_intervals(intervals):
    ordered = sorted(intervals)
    merged = [ordered[0]]
    for left, right in ordered[1:]:
        prev_left, prev_right = merged[-1]
        if left <= prev_right:
            merged[-1] = (prev_left, max(prev_right, right))
        else:
            merged.append((left, right))
    return merged


def assign_speaker(start, end, turns):
    """Use greatest temporal overlap; retain uncertainty and true overlapping speech."""
    if end <= start:
        return 'Uncertain speaker'
    by_speaker = {}
    for turn in turns:
        t_start = max(start, turn['start'])
        t_end = min(end, turn['end'])
        if t_end > t_start:
            by_speaker.setdefault(turn['speaker'], []).append((t_start, t_end))
    if not by_speaker:
        return 'Uncertain speaker'
    merged = {label: _merge_intervals(intervals) for label, intervals in by_speaker.items()}
    scores = {label: sum(seg_end - seg_start for seg_start, seg_end in intervals)
              for label, intervals in merged.items()}
    ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
    if len(ranked) > 1:
        events = []
        for intervals in merged.values():
            for seg_start, seg_end in intervals:
                events.append((seg_start, 1))
                events.append((seg_end, -1))
        # Order ends (-1) before starts (+1) at equal timestamps so sequential turns do not overlap.
        events.sort(key=lambda item: (item[0], item[1]))
        active = 0
        prev = start
        concurrent = 0.0
        for point, delta in events:
            if active >= 2 and point > prev:
                concurrent += point - prev
            active += delta
            prev = point
        if concurrent > max(0.03, (end - start) * .35):
            return 'Overlapping speakers'
    return ranked[0][0]


def group_words(words):
    rows = []
    for word in sorted(words, key=lambda w: (w['start'], w['end'])):
        if not word['text'].strip():
            continue
        if (rows and rows[-1]['speaker'] == word['speaker']
                and word['start'] - rows[-1]['end'] < 1.2
                and len(rows[-1]['text']) < 350):
            rows[-1]['text'] += ' ' + word['text'].strip()
            rows[-1]['end'] = max(rows[-1]['end'], word['end'])
        else:
            rows.append(dict(word, text=word['text'].strip()))
    return rows


def transcript_paths(folder, title):
    """Human-readable export names bounded for Windows paths; JSON stays stable."""
    folder = Path(folder)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', str(title or ''))
    name = re.sub(r'\s+', ' ', name).strip(' .') or 'Meeting'
    budget = min(100, 240 - len(str(folder.resolve()).encode('utf-16-le')) // 2
                 - len(' TRANSCRIPT.tmp.docx') - 1)
    if budget < 1:
        raise OSError('The meeting folder path is too long. Use a shorter save location.')
    name = name.encode('utf-16-le')[:budget * 2].decode('utf-16-le', errors='ignore').rstrip(' .') or 'M'
    return (folder / f'{name} TRANSCRIPT.txt', folder / f'{name} TRANSCRIPT.docx')


def export_transcript(folder, transcript):
    """Save JSON first so failed/locked Word exports can be retried."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    save_json(folder / 'transcript.json', transcript)
    names = transcript.get('names', {})
    title = transcript.get('title', 'Meeting transcript')
    created = transcript.get('created', '')
    text_path, word_path = transcript_paths(folder, title)
    notes = [TRANSCRIPT_NOTE]
    notes.extend(transcript.get('warnings', []))
    lines = [title, created, '', *notes, '']
    for row in transcript['rows']:
        speaker = names.get(row['speaker'], row['speaker'])
        lines.append(f"[{timestamp(row['start'])}] {speaker}: {row['text']}")
    text_temp = folder / f'.{uuid.uuid4().hex[:8]}.tmp.txt'
    try:
        text_temp.write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')
        _replace_with_retry(text_temp, text_path)
    except BaseException:
        _unlink_quietly(text_temp)
        raise
    from docx import Document
    from docx.shared import Pt
    doc = Document()
    doc.add_heading(_xml_safe(title), 0)
    doc.add_paragraph(_xml_safe(created))
    for note in notes:
        doc.add_paragraph(_xml_safe(note), style='Caption')
    doc.styles['Normal'].font.name = 'Calibri'
    doc.styles['Normal'].font.size = Pt(11)
    for row in transcript['rows']:
        p = doc.add_paragraph()
        speaker = _xml_safe(names.get(row['speaker'], row['speaker']))
        p.add_run(f"[{timestamp(row['start'])}] {speaker}: ").bold = True
        p.add_run(_xml_safe(row['text']))
    word_temp = folder / f'.{uuid.uuid4().hex[:8]}.tmp.docx'
    try:
        doc.save(word_temp)
        _replace_with_retry(word_temp, word_path)
    except BaseException:
        _unlink_quietly(word_temp)
        raise
    return text_path, word_path


def count_words(transcript):
    return sum(len(row['text'].split()) for row in transcript['rows'])


def reading_minutes(transcript, wpm=200):
    return max(1, math.ceil(count_words(transcript) / wpm))


def markdown_escape(text):
    """Keep transcript wording literal when pasted into a Markdown-rendering app."""
    return re.sub(r'([\\`*_\[\]<>|~#])', r'\\\1', text)


def transcript_markdown(transcript):
    names = transcript.get('names', {})
    notes = [TRANSCRIPT_NOTE, *transcript.get('warnings', [])]
    lines = [f"# {markdown_escape(transcript.get('title', 'Meeting transcript'))}", '', transcript.get('created', ''), '',
             *(f'> {markdown_escape(note)}' for note in notes), '']
    for row in transcript['rows']:
        speaker = names.get(row['speaker'], row['speaker'])
        lines += [f"**[{timestamp(row['start'])}] {markdown_escape(speaker)}:** {markdown_escape(row['text'])}", '']
    return '\n'.join(lines[:-1]) + '\n'


def discard_meeting(folder, root):
    """Move a meeting into Discarded so it leaves the library but stays recoverable."""
    source = Path(folder)
    target = Path(root) / 'Discarded' / source.name
    if target.exists():
        raise FileExistsError(f'{target} already exists.')
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        return source.rename(target)
    except OSError as error:
        if error.errno != errno.EXDEV and getattr(error, 'winerror', None) != 17:
            raise
        return Path(shutil.move(str(source), str(target)))


def models_ready():
    return all((MODELS / p).is_file() for p in
               ['whisper/model.bin', 'whisper/config.json', 'whisper/tokenizer.json',
                'segmentation.onnx', 'embedding.onnx', 'ready.json'])


def _load_meeting_manifest(folder):
    manifest = json.loads((Path(folder) / 'meeting.json').read_text(encoding='utf-8'))
    if not isinstance(manifest, dict):
        raise ValueError('Invalid meeting.json: expected a JSON object.')
    missing = [field for field in ('title', 'created')
               if not isinstance(manifest.get(field), str) or not manifest[field].strip()]
    if missing:
        raise ValueError(f"Invalid meeting.json: missing required field(s): {', '.join(missing)}.")
    if not isinstance(manifest.get('warnings', []), list):
        raise ValueError('Invalid meeting.json: warnings must be a list.')
    if not isinstance(manifest.get('live_names', {}), dict):
        raise ValueError('Invalid meeting.json: live_names must be an object.')
    return manifest


def process_meeting(folder, speaker_count, progress):
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    if not models_ready():
        raise RuntimeError('Local speech models are missing. Run Setup.cmd first.')
    folder = Path(folder)
    manifest = _load_meeting_manifest(folder)

    import numpy as np
    import sherpa_onnx as so
    from local_whisper import whisper_model
    from local_audio import decode_audio
    WhisperModel = whisper_model()

    progress('Loading the local speech model…')
    model = WhisperModel(str(MODELS / 'whisper'), device='cpu', compute_type='int8',
                         cpu_threads=max(1, min(8, (os.cpu_count() or 4) - 1)),
                         local_files_only=True)
    words = []
    meeting_turns = []
    warnings = list(manifest.get('warnings', []))
    track_errors = {}
    missing_tracks = []
    for source in ('meeting', 'microphone'):
        path = folder / f'{source}.wav'
        if not path.is_file():
            missing_tracks.append(source)
            warnings.append(f'Missing {source} recording.')
            continue
        samples = None
        try:
            progress(f'Reading {source} audio…')
            samples = decode_audio(str(path), sampling_rate=16000)
            if not len(samples) or float(np.max(np.abs(samples))) < .001:
                warnings.append(f'No audible signal captured from {source}.')
                continue
            turns = []
            if source == 'meeting':
                progress('Separating meeting speakers locally…')
                cfg = so.OfflineSpeakerDiarizationConfig(
                    segmentation=so.OfflineSpeakerSegmentationModelConfig(
                        pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(
                            model=str(MODELS / 'segmentation.onnx')), num_threads=2),
                    embedding=so.SpeakerEmbeddingExtractorConfig(
                        model=str(MODELS / 'embedding.onnx'), num_threads=2),
                    clustering=so.FastClusteringConfig(num_clusters=speaker_count or -1, threshold=.5),
                    min_duration_on=.3, min_duration_off=.5)
                if not cfg.validate():
                    raise RuntimeError('Speaker model configuration is invalid. Run Setup.cmd again.')
                diarizer = so.OfflineSpeakerDiarization(cfg)
                try:
                    def report(done, total):
                        progress(f'Separating speakers: {done * 100 // max(1, total)}%')
                        return 0
                    result = diarizer.process(samples, callback=report).sort_by_start_time()
                finally:
                    del diarizer
                labels = {}
                for turn in result:
                    labels.setdefault(turn.speaker, f'Speaker {len(labels) + 1}')
                    turns.append({'start': turn.start, 'end': turn.end, 'speaker': labels[turn.speaker]})
                if not turns:
                    warnings.append('No confident speaker turns found in meeting audio.')
            progress(f'Transcribing {source} audio…')
            segments, _ = model.transcribe(samples, language='en', beam_size=5,
                                           word_timestamps=True, vad_filter=True,
                                           condition_on_previous_text=False)
            duration = len(samples) / 16000
            source_words = []
            for segment in segments:
                progress(f'Transcribing {source}: {min(100, int(segment.end * 100 / duration))}%')
                for word in segment.words or []:
                    source_words.append({'start': word.start, 'end': word.end, 'text': word.word,
                                         'speaker': 'You' if source == 'microphone' else
                                         assign_speaker(word.start, word.end, turns)})
            words.extend(source_words)
            if source == 'meeting':
                meeting_turns = turns
        except Exception as exc:
            track_errors[source] = exc
            warnings.append(f'Could not process {source} audio ({exc}); kept raw audio for recovery.')
        finally:
            del samples
    rows = group_words(words)
    partial_recovery = bool(track_errors or missing_tracks)
    if partial_recovery and not rows:
        details = '; '.join([f'{src}: {err}' for src, err in track_errors.items()] +
                            [f'missing {src}' for src in missing_tracks])
        raise RuntimeError(f'Could not process recorded audio ({details}). Raw audio files were preserved.')
    if (partial_recovery or not rows) and (folder / 'transcript.json').exists():
        failed = ', '.join([*track_errors, *missing_tracks])
        reason = f'Could not process {failed} audio.' if failed else 'No speech was recognized.'
        raise RuntimeError(f'{reason} The existing transcript, exports and raw recordings were preserved.')
    from speaker_notes import final_names
    names, name_warnings = final_names(folder, manifest.get('live_names', {}), meeting_turns)
    warnings.extend(name_warnings)
    transcript = {'title': manifest['title'], 'created': manifest['created'],
                  'names': names, 'live_names': manifest.get('live_names', {}),
                  'warnings': warnings, 'rows': rows}
    if partial_recovery:
        transcript['partial_recovery'] = True
    if not transcript['rows']:
        transcript['warnings'].append('No speech was recognized. Check both audio sources before the next meeting.')
    progress('Saving Word and text files…')
    export_transcript(folder, transcript)
    return transcript
