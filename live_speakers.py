"""Bounded, meeting-local voice matching for provisional live speaker labels."""
import math

UNKNOWN = 'Meeting audio'


def speaker_label(key):
    return 'Speaker ' + key.split(':', 1)[1] if key.startswith('live:') else key


class VoiceBank:
    def __init__(self, threshold=.60, margin=.08, limit=30):
        self.threshold, self.margin, self.limit = threshold, margin, limit
        self.voices = []
        self.samples = {}

    def identify(self, embedding):
        norm = math.sqrt(sum(v * v for v in embedding))
        if not norm or not math.isfinite(norm):
            return UNKNOWN
        vector = [v / norm for v in embedding]
        if self.voices and len(vector) != len(self.voices[0]):
            return UNKNOWN
        scores = sorted(((sum(a * b for a, b in zip(vector, voice)), i)
                         for i, voice in enumerate(self.voices)), reverse=True)
        if scores and scores[0][0] >= self.threshold:
            if len(scores) > 1 and scores[0][0] - scores[1][0] < self.margin:
                return UNKNOWN
            return f'live:{scores[0][1] + 1}'
        if scores and scores[0][0] >= self.threshold - .12:
            return UNKNOWN
        if len(self.voices) >= self.limit:
            return UNKNOWN
        self.voices.append(vector)
        return f'live:{len(self.voices)}'

    def remember(self, key, start, end):
        if key == UNKNOWN or end - start < 1.2:
            return
        samples = self.samples.setdefault(key, [])
        if any(max(start, s['start']) < min(end, s['end']) for s in samples):
            return
        samples.append({'start': start, 'end': end})
        if len(samples) > 16:
            del samples[8]

    def snapshot(self):
        return {f'live:{i + 1}': self.samples.get(f'live:{i + 1}', [])
                for i in range(len(self.voices))}


class LiveSpeakers:
    def __init__(self, models):
        import sherpa_onnx as so
        embedding = so.SpeakerEmbeddingExtractorConfig(model=str(models / 'embedding.onnx'), num_threads=1)
        config = so.OfflineSpeakerDiarizationConfig(
            segmentation=so.OfflineSpeakerSegmentationModelConfig(
                pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(models / 'segmentation.onnx')),
                num_threads=1), embedding=embedding,
            clustering=so.FastClusteringConfig(num_clusters=-1, threshold=.5),
            min_duration_on=.3, min_duration_off=.5)
        if not config.validate() or not embedding.validate():
            raise ValueError('Local speaker models are unavailable.')
        self.diarizer = so.OfflineSpeakerDiarization(config)
        self.extractor = so.SpeakerEmbeddingExtractor(embedding)
        self.bank = VoiceBank()

    def turns(self, samples, offset, commit_start, commit_end):
        import numpy as np
        raw = self.diarizer.process(samples).sort_by_start_time()
        clean = []
        for turn in raw:
            if any(other.speaker != turn.speaker and
                   max(turn.start, other.start) < min(turn.end, other.end) for other in raw):
                continue
            left, right = max(turn.start, commit_start-offset), min(turn.end, commit_end-offset)
            if right > left:
                clean.append((turn.speaker, left, right))
        mapping = {}
        for local in dict.fromkeys(t[0] for t in clean):
            spans = [(a, b) for key, a, b in clean if key == local]
            if sum(b-a for a, b in spans) < 1.2:
                mapping[local] = UNKNOWN
                continue
            audio = np.concatenate([samples[int(a*16000):int(b*16000)] for a, b in spans])
            stream = self.extractor.create_stream()
            stream.accept_waveform(sample_rate=16000, waveform=audio)
            stream.input_finished()
            key = self.bank.identify(self.extractor.compute(stream)) if self.extractor.is_ready(stream) else UNKNOWN
            mapping[local] = key
            for a, b in spans:
                self.bank.remember(key, offset+a, offset+b)
        return [{'start': offset+t.start, 'end': offset+t.end,
                 'speaker': mapping.get(t.speaker, UNKNOWN)} for t in raw]


def word_speaker(start, end, turns):
    midpoint = (start + end) / 2
    labels = {t['speaker'] for t in turns if t['start'] <= midpoint < t['end']}
    return next(iter(labels)) if len(labels) == 1 else UNKNOWN
