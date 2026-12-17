"""Explicit one-time download step. Runtime transcription never calls this file."""
import hashlib
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import urllib.request

from core import MODELS, save_json

WHISPER_REPO = 'Systran/faster-whisper-small.en'
WHISPER_REVISION = 'd1d751a5f8271d482d14ca55d9e2deeebbae577f'
WHISPER_HASHES = {
    'config.json': '666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae',
    'model.bin': '62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a',
    'tokenizer.json': '929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df',
    'vocabulary.txt': 'ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf',
}
SEGMENTATION = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2'
SEGMENTATION_ARCHIVE_HASH = '24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488'
SEGMENTATION_FILES = {
    'LICENSE': ('segmentation-LICENSE', '14d7016ad68e7394d6e6b78d96cc2ae431c905287b89674cfdf021e79e62b8ba'),
    'README.md': ('segmentation-README.md', '0380ed76a50efcc421dc62f251ed06e8349688466beac3177bee6e00dc336bfc'),
    'model.int8.onnx': ('segmentation.onnx', 'd582f4b4c6b48205de7e0643c57df0df5615a3c176189be3fc461e9d18827b5d'),
}
EMBEDDING = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/nemo_en_titanet_small.onnx'
EMBEDDING_HASH = 'ad4a1802485d8b34c722d2a9d04249662f2ece5d28a7a039063ca22f515a789e'


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def matches_hash(path, expected_sha256):
    try:
        return sha256(path) == expected_sha256
    except FileNotFoundError:
        return False


def write_verified(source, path, expected_sha256):
    output = tempfile.NamedTemporaryFile(dir=path.parent, prefix=f'{path.name}.',
                                         suffix='.part', delete=False)
    temporary = Path(output.name)
    try:
        with output:
            shutil.copyfileobj(source, output)
        if not matches_hash(temporary, expected_sha256):
            raise RuntimeError(f'SHA-256 mismatch for {path.name}.')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def download(url, path, expected_sha256):
    request = urllib.request.Request(url, headers={'User-Agent': 'MeetingScribe-local-setup/1.0'})
    with urllib.request.urlopen(request, timeout=120) as response:
        write_verified(response, path, expected_sha256)


def install_segmentation():
    missing = [(member, MODELS / name, digest) for member, (name, digest) in SEGMENTATION_FILES.items()
               if not matches_hash(MODELS / name, digest)]
    if not missing:
        return
    print('Downloading speaker segmentation model…', flush=True)
    with tempfile.TemporaryDirectory(dir=MODELS) as directory:
        archive = Path(directory) / 'segmentation.tar.bz2'
        download(SEGMENTATION, archive, SEGMENTATION_ARCHIVE_HASH)
        with tarfile.open(archive, 'r:bz2') as bundle:
            for member, path, digest in missing:
                entry = bundle.getmember(f'sherpa-onnx-pyannote-segmentation-3-0/{member}')
                if not entry.isfile():
                    raise RuntimeError(f'Unexpected file in segmentation archive: {member}')
                with bundle.extractfile(entry) as source:
                    write_verified(source, path, digest)


def main():
    MODELS.mkdir(exist_ok=True)
    print('Preparing English transcription model (small.en). Audio is never uploaded.', flush=True)
    whisper_dir = MODELS / 'whisper'
    whisper_dir.mkdir(exist_ok=True)
    whisper_url = f'https://huggingface.co/{WHISPER_REPO}/resolve/{WHISPER_REVISION}'
    for name, digest in WHISPER_HASHES.items():
        path = whisper_dir / name
        if not matches_hash(path, digest):
            print(f'Downloading Whisper {name}…', flush=True)
            download(f'{whisper_url}/{name}', path, digest)
    install_segmentation()
    embedding = MODELS / 'embedding.onnx'
    if not matches_hash(embedding, EMBEDDING_HASH):
        print('Downloading speaker embedding model…', flush=True)
        download(EMBEDDING, embedding, EMBEDDING_HASH)
    print('Checking that the verified models load on this PC…', flush=True)
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
    from local_whisper import whisper_model
    import sherpa_onnx as so
    WhisperModel = whisper_model()
    model = WhisperModel(str(whisper_dir), device='cpu', compute_type='int8', local_files_only=True)
    del model
    cfg = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(MODELS / 'segmentation.onnx'))),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(MODELS / 'embedding.onnx')),
        clustering=so.FastClusteringConfig(num_clusters=-1, threshold=.5))
    if not cfg.validate():
        raise RuntimeError('Speaker models did not validate.')
    diarizer = so.OfflineSpeakerDiarization(cfg)
    del diarizer
    hashes = {'whisper/model.bin': WHISPER_HASHES['model.bin'],
              'segmentation.onnx': SEGMENTATION_FILES['model.int8.onnx'][1],
              'embedding.onnx': EMBEDDING_HASH}
    save_json(MODELS / 'ready.json', {'asr': WHISPER_REPO, 'whisper_revision': WHISPER_REVISION,
                                    'segmentation_url': SEGMENTATION, 'embedding_url': EMBEDDING,
                                    'downloaded_file_hashes': hashes})
    print('Setup complete. Open Start MeetingScribe.cmd.', flush=True)


if __name__ == '__main__':
    main()
