# Build the Windows installer

Use Windows x64, Python 3.12 with Tcl/Tk, Git, and NSIS 3.x. From a committed checkout, run `Setup.cmd` to install the dependencies and download the pinned, hash-checked models. Install the build dependencies and run the staging helper:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3 pefile
.\packaging\Build-Update.ps1 -BuildOnly
```

The helper stages Git-tracked source and validated models outside the checkout. It freezes the app with PyInstaller, prepares the payload and notices, compiles a single unsigned NSIS executable, and prints the installer and application SHA-256 hashes. The NSIS license page and installed program folder use the root MIT + No Claude (see LICENSE.txt) license. See the [build and verification recipe](../docs/PREVIEW-BUILD.md) and [Windows update options](../docs/WINDOWS-UPDATE.md).

The **Windows installer** workflow uses the same helper on `windows-latest` with Python 3.12 x64 and NSIS 3.12 from Chocolatey. It runs synthetic tests and uses `setup_models.py` to fetch and validate models before packaging. Workflow dispatch produces artifacts only. Pushing a matching version tag also creates a draft release. Checksummed model downloads, Chocolatey, and access to Python wheels are build dependencies. A successful build still needs payload rights review and clean-PC acceptance before publishing.

The payload excludes PyAV/FFmpeg and copied Microsoft runtime DLLs. Setup downloads a missing Visual C++ prerequisite directly from Microsoft and checks its signature. Install is per user in `%LOCALAPPDATA%\Programs\MeetingScribe`. Uninstall preserves settings and recordings.
