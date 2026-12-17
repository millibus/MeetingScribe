"""Meeting-local name hints. No voice identities are stored across meetings."""
import math
import json
from collections import defaultdict


def clean_name(value):
    name = ' '.join(str(value).split())
    if not name or len(name) > 80:
        raise ValueError('Enter a participant name of 1–80 characters.')
    return name


def make_note(name, start, end=None, source='meeting'):
    start = float(start)
    end = start if end is None else float(end)
    if not all(math.isfinite(v) for v in (start, end)) or start < 0 or end < start:
        raise ValueError('Invalid speaker note time.')
    if source not in ('meeting', 'microphone'):
        raise ValueError('Invalid audio source.')
    return {'name': clean_name(name), 'start': start, 'end': end, 'source': source}


def resolve_names(notes, turns):
    """Require one unambiguous diarized voice at every point in a named sample.

    Never guess across silence, overlapping voices or conflicting names. The
    model's labels remain stable; accepted names go in the export name map.
    """
    candidates = defaultdict(set)
    unresolved = 0
    for raw in notes:
        try:
            note = make_note(raw['name'], raw['start'], raw.get('end'), raw.get('source', 'meeting'))
        except (ValueError, TypeError, KeyError):
            unresolved += 1
            continue
        if note['source'] == 'microphone':
            candidates['You'].add(note['name'])
            continue
        start, end = note['start'], note['end']
        matching = [t for t in turns if
                    (t['start'] <= start < t['end'] if end == start else
                     max(start, t['start']) < min(end, t['end']))]
        labels = {t['speaker'] for t in matching}
        spans = sorted((max(start, t['start']), min(end, t['end'])) for t in matching)
        covered, cursor = 0.0, start
        for left, right in spans:
            covered += max(0, right - max(left, cursor))
            cursor = max(cursor, right)
        if len(labels) == 1 and (end == start or covered >= .8 * (end - start)):
            candidates[next(iter(labels))].add(note['name'])
        else:
            unresolved += 1
    names = {speaker: next(iter(values)) for speaker, values in candidates.items() if len(values) == 1}
    conflicts = sum(len(values) > 1 for values in candidates.values())
    warnings = []
    if unresolved:
        warnings.append(f'{unresolved} speaker name note(s) could not be matched to one clear voice; review names.')
    if conflicts:
        warnings.append(f'{conflicts} detected voice(s) had conflicting name notes; automatic labels were kept.')
    return names, warnings


def final_names(folder, live_names, turns):
    if not live_names:
        return {}, []
    from live_speakers import speaker_label
    notes, warnings = [], []
    try:
        path = folder / '.live' / 'speakers.json'
        if path.stat().st_size > 2_000_000:
            raise ValueError('Speaker samples too large')
        samples = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(samples, dict):
            raise ValueError('Invalid speaker samples')
    except (OSError, ValueError):
        samples = {}
    for key, name in live_names.items():
        try:
            name = clean_name(name)
        except ValueError:
            continue
        if key == 'You':
            notes.append(make_note(name, 0, 0, 'microphone'))
        else:
            spans = samples.get(key, [])
            valid = []
            if isinstance(spans, list):
                for span in spans[:16]:
                    try:
                        note = make_note(name, span['start'], span['end'])
                        if note['end'] - note['start'] >= 1.2:
                            valid.append(note)
                    except (KeyError, ValueError, TypeError):
                        continue
            notes.extend(valid)
            if not valid:
                warnings.append(f'Live name {speaker_label(key)} = {name} has no usable voice sample; review it manually.')
    names, issues = resolve_names(notes, turns)
    warnings.extend(issues)
    if issues:
        warnings.append('Saved live names: ' + '; '.join(f'{speaker_label(k)} = {v}' for k, v in live_names.items()))
    return names, warnings
