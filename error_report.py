"""Private, local processing diagnostics. Never include transcript or audio data."""
import hashlib
import json
from pathlib import Path
import sys
import traceback
from datetime import datetime, timezone

from version import VERSION


def save_processing_error(folder, exc):
    """Diagnostic failures must never hide the original processing error."""
    try:
        report = {
            'version': VERSION,
            'time': datetime.now(timezone.utc).isoformat(),
            'frozen': bool(getattr(sys, 'frozen', False)),
            'traceback': ''.join(traceback.format_exception(exc)),
        }
        if report['frozen']:
            report['executable_sha256'] = hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()
        path = Path(folder) / 'processing-error.json'
        path.write_text(json.dumps(report, indent=2), encoding='utf-8')
        return path
    except Exception:
        return None
