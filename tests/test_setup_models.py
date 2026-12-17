import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import setup_models


def digest(content):
    return hashlib.sha256(content).hexdigest()


class ModelSetupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.models = Path(directory.name) / 'models'
        whisper = self.models / 'whisper'
        whisper.mkdir(parents=True)
        self.whisper_weights = whisper / 'model.bin'
        self.whisper_weights.write_bytes(b'whisper')
        self.embedding = self.models / 'embedding.onnx'
        self.segmentation_files = {
            'model.int8.onnx': ('segmentation.onnx', b'segmentation'),
            'LICENSE': ('segmentation-LICENSE', b'license'),
            'README.md': ('segmentation-README.md', b'readme'),
        }
        for name, content in self.segmentation_files.values():
            (self.models / name).write_bytes(content)
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode='w:bz2') as archive:
            for member, (_, content) in self.segmentation_files.items():
                entry = tarfile.TarInfo('sherpa-onnx-pyannote-segmentation-3-0/' + member)
                entry.size = len(content)
                archive.addfile(entry, io.BytesIO(content))
        self.archive = buffer.getvalue()
        settings = patch.multiple(
            setup_models, MODELS=self.models, WHISPER_HASHES={'model.bin': digest(b'whisper')},
            EMBEDDING_HASH=digest(b'embedding'), SEGMENTATION_ARCHIVE_HASH=digest(self.archive),
            SEGMENTATION_FILES={member: (name, digest(content))
                                for member, (name, content) in self.segmentation_files.items()},
        )
        settings.start()
        self.addCleanup(settings.stop)
        self.whisper_model = Mock()
        runtimes = patch.dict('sys.modules', {
            'faster_whisper': SimpleNamespace(WhisperModel=self.whisper_model),
            'sherpa_onnx': Mock(),
        })
        runtimes.start()
        self.addCleanup(runtimes.stop)
        adapter = patch('local_whisper.install_audio_adapter')
        adapter.start()
        self.addCleanup(adapter.stop)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)

    def test_rejects_downloaded_embedding_with_wrong_sha256(self):
        with patch.object(setup_models.urllib.request, 'urlopen',
                          return_value=io.BytesIO(b'wrong embedding')), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'SHA-256 mismatch.*embedding.onnx'):
                setup_models.main()

        self.assertFalse(self.embedding.exists())
        self.assertEqual(list(self.models.rglob('*.part')), [])
        self.assertFalse((self.models / 'ready.json').exists())
        self.whisper_model.assert_not_called()

    def test_rejects_archive_before_extracting_even_when_it_parses(self):
        self.embedding.write_bytes(b'embedding')
        segmentation = self.models / 'segmentation.onnx'
        segmentation.unlink()
        with patch.object(setup_models, 'SEGMENTATION_ARCHIVE_HASH', '0' * 64), \
                patch.object(setup_models.urllib.request, 'urlopen', return_value=io.BytesIO(self.archive)), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'SHA-256 mismatch.*segmentation.tar.bz2'):
                setup_models.main()
        self.assertFalse(segmentation.exists())
        self.assertEqual(list(self.models.rglob('*.part')), [])
        self.whisper_model.assert_not_called()

    def test_bad_whisper_retry_preserves_existing_file_and_uses_pinned_url(self):
        self.embedding.write_bytes(b'embedding')
        self.whisper_weights.write_bytes(b'previous model')
        with patch.object(setup_models.urllib.request, 'urlopen',
                          return_value=io.BytesIO(b'wrong whisper')) as request, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'SHA-256 mismatch.*model.bin'):
                setup_models.main()

        self.assertEqual(self.whisper_weights.read_bytes(), b'previous model')
        self.assertIn(f'/resolve/{setup_models.WHISPER_REVISION}/model.bin',
                      request.call_args.args[0].full_url)
        self.assertEqual(list(self.models.rglob('*.part')), [])
        self.whisper_model.assert_not_called()

    def test_success_installs_verified_models_and_records_pinned_hashes(self):
        (self.models / 'segmentation.onnx').unlink()
        with patch.object(setup_models.urllib.request, 'urlopen',
                          side_effect=[io.BytesIO(self.archive), io.BytesIO(b'embedding')]), \
                contextlib.redirect_stdout(io.StringIO()):
            setup_models.main()

        self.assertEqual(self.embedding.read_bytes(), b'embedding')
        for name, content in self.segmentation_files.values():
            self.assertEqual((self.models / name).read_bytes(), content)
        self.assertEqual(list(self.models.rglob('*.part')), [])
        self.whisper_model.assert_called_once()
        ready = json.loads((self.models / 'ready.json').read_text(encoding='utf-8'))
        self.assertEqual(ready['whisper_revision'], setup_models.WHISPER_REVISION)
        self.assertEqual(ready['downloaded_file_hashes'], {
            'whisper/model.bin': digest(b'whisper'),
            'segmentation.onnx': digest(b'segmentation'),
            'embedding.onnx': digest(b'embedding'),
        })

    def test_matching_local_files_can_be_reused_without_network(self):
        self.embedding.write_bytes(b'embedding')
        with patch.object(setup_models.urllib.request, 'urlopen') as request, \
                contextlib.redirect_stdout(io.StringIO()):
            setup_models.main()

        request.assert_not_called()
        self.whisper_model.assert_called_once()
