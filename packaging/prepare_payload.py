"""Build the installer payload without including recordings, settings or caches."""
from importlib import metadata
from pathlib import Path
import shutil
import sys
import runpy
import hashlib
import json

source = Path(__file__).resolve().parents[1]
version = runpy.run_path(str(source / 'version.py'))
(source / 'packaging' / 'version.nsh').write_text(
    f'!define APP_VERSION "{version["VERSION"]}"\n!define WINDOWS_VERSION "{version["WINDOWS_VERSION"]}"\n',
    encoding='utf-8')
payload = Path(sys.argv[1]).resolve()
assert (payload / 'MeetingScribe.exe').is_file()
model_manifest = json.loads((source / 'models' / 'ready.json').read_text(encoding='utf-8'))
model_hashes = {name.replace('\\', '/'): value
                for name, value in model_manifest['downloaded_file_hashes'].items()}
for name in ('whisper/model.bin', 'segmentation.onnx', 'embedding.onnx'):
    expected = model_hashes[name]
    with (source / 'models' / name).open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != expected:
        raise RuntimeError(f'Model hash mismatch: {name}')
for name in ['segmentation.onnx', 'embedding.onnx', 'ready.json', 'segmentation-LICENSE', 'segmentation-README.md',
             'whisper/model.bin', 'whisper/config.json', 'whisper/tokenizer.json', 'whisper/vocabulary.txt']:
    target = payload / 'models' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / 'models' / name, target)
licenses = payload / 'licenses'
licenses.mkdir(exist_ok=True)
inventory = []
for dist in metadata.distributions():
    name = dist.metadata['Name']
    if name.lower() in ('av', 'pip', 'pyinstaller', 'pyinstaller-hooks-contrib', 'altgraph', 'pefile', 'pywin32-ctypes'):
        continue
    inventory.append(f'{name} {dist.version}')
    target_dir = licenses / name
    target_dir.mkdir(exist_ok=True)
    (target_dir / 'METADATA.txt').write_text(dist.read_text('METADATA') or name, encoding='utf-8')
    for file in dist.files or []:
        if any(token in file.name.lower() for token in ('license', 'copying', 'notice', 'copyright')):
            original = Path(dist.locate_file(file))
            if original.is_file() and original.suffix.lower() not in ('.py', '.pyc', '.pyd'):
                dest = target_dir / str(file).replace('/', '_').replace('\\', '_').replace(':', '_')
                shutil.copy2(original, dest)
base = Path(sys.base_prefix)
if (base / 'LICENSE.txt').exists():
    shutil.copy2(base / 'LICENSE.txt', licenses / 'Python-LICENSE.txt')
for component in ('tcl8.6', 'tk8.6'):
    license_path = base / 'tcl' / component / 'license.terms'
    if not license_path.exists() and component == 'tcl8.6':
        license_path = source / 'packaging' / 'runtime-licenses' / 'tcl8.6.12-license.terms'
    if license_path.exists():
        shutil.copy2(license_path, licenses / (component + '-license.terms'))
    else:
        raise RuntimeError(f'Missing runtime license: {component}')
(licenses / 'PACKAGE-VERSIONS.txt').write_text('\n'.join(sorted(inventory)), encoding='utf-8')
bootloader_dist = metadata.distribution('pyinstaller')
bootloader_notice = next(file for file in bootloader_dist.files
                         if file.name == 'COPYING.txt')
shutil.copy2(bootloader_dist.locate_file(bootloader_notice), licenses / 'PyInstaller-COPYING.txt')
for name in ('USER-GUIDE.txt', 'THIRD-PARTY-NOTICES.txt'):
    shutil.copy2(source / 'packaging' / name, payload / name)
shutil.copy2(source / 'docs' / 'PRIVACY.md', payload / 'PRIVACY-NOTICE.txt')
shutil.copy2(source / 'LICENSE.txt', payload / 'LICENSE.txt')

for file in payload.rglob('*'):
    if file.is_file() and (file.parent.name == 'av.libs' or
            file.name.lower().startswith(('libx264', 'libx265', 'avcodec', 'avformat', 'avutil',
                                         'swresample', 'swscale', 'msvcp', 'vcruntime', 'concrt', 'vcomp'))):
        raise RuntimeError(f'Unexpected codec or Microsoft runtime in payload: {file.name}')
for file in (source / 'packaging' / 'model-licenses').glob('*'):
    shutil.copy2(file, licenses / file.name)

def nsis_escape(text):
    return text.replace('$', '$$').replace('"', '$\\"')
lines = []
for file in sorted(payload.rglob('*')):
    if file.is_file():
        relative = nsis_escape(str(file.relative_to(payload)))
        lines.append(f'  Delete "$INSTDIR\\{relative}"')
directories = sorted((p for p in payload.rglob('*') if p.is_dir()), key=lambda p: len(p.parts), reverse=True)
for directory in directories:
    relative = nsis_escape(str(directory.relative_to(payload)))
    lines.append(f'  RMDir "$INSTDIR\\{relative}"')
(source / 'packaging' / 'uninstall-files.nsh').write_text('\n'.join(lines) + '\n', encoding='utf-8')

obsolete = []
if len(sys.argv) > 2:
    previous = Path(sys.argv[2]).resolve()
    if not (previous / 'MeetingScribe.exe').is_file() or previous == payload:
        raise RuntimeError('Previous payload must be a separate built application.')
    for file in sorted(previous.rglob('*')):
        if file.is_file() and not (payload / file.relative_to(previous)).exists():
            relative = nsis_escape(str(file.relative_to(previous)))
            obsolete.append(f'  Delete "$INSTDIR\\{relative}"')
    for directory in sorted((p for p in previous.rglob('*') if p.is_dir()),
                            key=lambda p: len(p.parts), reverse=True):
        if not (payload / directory.relative_to(previous)).exists():
            relative = nsis_escape(str(directory.relative_to(previous)))
            obsolete.append(f'  RMDir "$INSTDIR\\{relative}"')
(source / 'packaging' / 'obsolete-files.nsh').write_text('\n'.join(obsolete) + '\n', encoding='utf-8')
print(f'Payload ready: {sum(p.stat().st_size for p in payload.rglob("*") if p.is_file()) / 1024**2:.1f} MiB')
