"""Point wheel-renamed MSVC imports at the recipient's Microsoft runtime.

Only staged, unsigned binaries are changed. Original environment/wheel files
are untouched. Other dependencies, exports and executable code are unchanged.
"""
import hashlib
import json
from pathlib import Path
import re
import sys

import pefile

RENAMED = re.compile(r'^(msvcp\d+(?:_\d+)?|vcruntime\d+(?:_\d+)?|concrt\d+|vcomp\d+)-[0-9a-f]{32}\.dll$', re.I)


def normalize(payload):
    payload = Path(payload).resolve()
    changes = []
    for path in sorted(payload.rglob('*')):
        if path.suffix.lower() not in ('.dll', '.pyd', '.exe'):
            continue
        original = path.read_bytes()
        pe = pefile.PE(data=original)
        replacements = []
        for entry in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', []):
            name = entry.dll.decode('ascii')
            match = RENAMED.fullmatch(name)
            if match:
                replacements.append((pe.get_offset_from_rva(entry.struct.Name), name, match[1].lower() + '.dll'))
        for entry in getattr(pe, 'DIRECTORY_ENTRY_DELAY_IMPORT', []):
            if RENAMED.fullmatch(entry.dll.decode('ascii')):
                raise RuntimeError('Renamed delay import needs explicit review: ' + path.name)
        if not replacements:
            pe.close()
            continue
        if pe.OPTIONAL_HEADER.DATA_DIRECTORY[4].VirtualAddress:
            raise RuntimeError('Refusing to change a signed native binary: ' + path.name)
        updated = bytearray(original)
        for offset, old, new in replacements:
            if updated[offset:offset + len(old)] != old.encode('ascii'):
                raise RuntimeError('Import table did not match expected bytes: ' + path.name)
            updated[offset:offset + len(old) + 1] = new.encode('ascii').ljust(len(old) + 1, b'\0')
        pe.close()
        patched = pefile.PE(data=bytes(updated))
        patched.OPTIONAL_HEADER.CheckSum = patched.generate_checksum()
        patched.write(str(path))
        patched.close()
        changes.append({'file': path.relative_to(payload).as_posix(),
                        'original_sha256': hashlib.sha256(original).hexdigest(),
                        'packaged_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                        'imports': [{'from': old, 'to': new} for _, old, new in replacements]})
    notices = payload / 'licenses'
    notices.mkdir(exist_ok=True)
    (notices / 'NATIVE-RUNTIME-IMPORT-CHANGES.json').write_text(json.dumps(changes, indent=2), encoding='utf-8')
    print(f'Normalized Microsoft runtime import names in {len(changes)} staged binaries.')


if __name__ == '__main__':
    normalize(sys.argv[1])
