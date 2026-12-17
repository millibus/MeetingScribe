"""Installation verification using optional pre-existing test audio; never records."""
import json
from pathlib import Path
import sys
import traceback
import hashlib


def verify_install(args):
    output = Path(args[0])
    from version import VERSION
    report = {'passed': False, 'frozen': bool(getattr(sys, 'frozen', False)), 'version': VERSION}
    if report['frozen']:
        report['executable_sha256'] = hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()
    try:
        from core import models_ready, ROOT, DATA_ROOT, process_meeting
        import pyaudiowpatch
        import docx
        import sherpa_onnx
        from local_whisper import whisper_model
        WhisperModel = whisper_model()
        assert 'av' not in sys.modules, 'Unexpected PyAV import'
        report['pyav_loaded'] = False
        from app import App
        assert models_ready(), 'Models missing from installation'
        ui = App()
        ui.withdraw()
        ui.update()
        ui.update_idletasks()
        report['ui_loaded'] = True
        report['install_path'] = str(ROOT)
        report['settings_path'] = str(DATA_ROOT)
        ui.destroy()
        if len(args) > 1:
            import socket
            def no_network(*a, **kw):
                raise RuntimeError('Unexpected network connection during local inference')
            socket.socket.connect = no_network
            socket.create_connection = no_network
            result = process_meeting(Path(args[1]), 2, lambda _: None)
            labels = {r['speaker'] for r in result['rows']}
            assert {'Speaker 1', 'Speaker 2', 'You'} <= labels, str(labels)
            report['speakers'] = sorted(labels)
            report['transcript_rows'] = len(result['rows'])
            assert 'av' not in sys.modules, 'Unexpected PyAV import during inference'
        report['passed'] = True
    except Exception:
        report['error'] = traceback.format_exc()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    return 0 if report['passed'] else 1
