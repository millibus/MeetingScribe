from pathlib import Path
import runpy
from PyInstaller.utils.hooks import collect_all, copy_metadata

source = Path(SPECPATH).parent
datas = [(str(source / 'assets'), 'assets')]
binaries = []
hiddenimports = ['diagnostics']
for package in ('faster_whisper', 'sherpa_onnx', 'ctranslate2', 'pyaudiowpatch', 'docx'):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h
for distribution in ('faster-whisper', 'huggingface-hub', 'tokenizers', 'ctranslate2'):
    datas += copy_metadata(distribution)
a = Analysis([str(source / 'app.py')], pathex=[str(source)], binaries=binaries,
             datas=datas, hiddenimports=hiddenimports, hookspath=[], hooksconfig={},
             runtime_hooks=[], excludes=['av', 'pytest', 'IPython', 'matplotlib', 'torch', 'tensorflow'], noarchive=False)
# Microsoft setup supplies these in the Windows system runtime location. Do
# not copy development-PC/VCLibs runtime binaries into the redistributed app.
runtime_prefixes = ('msvcp', 'vcruntime', 'concrt', 'vcomp')
a.binaries = [entry for entry in a.binaries
              if not Path(entry[0]).name.lower().startswith(runtime_prefixes)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='MeetingScribe',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, icon=str(source / 'assets' / 'MeetingScribe.ico'))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='MeetingScribe')
normalizer = runpy.run_path(str(source / 'packaging' / 'normalize_runtime_imports.py'))
normalizer['normalize'](Path(DISTPATH) / 'MeetingScribe')
