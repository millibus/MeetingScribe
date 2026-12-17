# Updating MeetingScribe in place on Windows

This guide covers two local ways to update MeetingScribe on Windows from updated `main`, without overwriting your recordings or settings.

| Mode | Best for | Typical update time | Command |
|---|---|---|---|
| **Option A: Source mode** | Fastest day-to-day updates from Git | ~2 seconds (when dependencies & models are unchanged) | Double-click `Update.cmd` |
| **Option B: Installed app (`.exe`)** | Updating the pinned taskbar / Start Menu app | 1–3 minutes (local PyInstaller + NSIS rebuild) | Double-click `packaging\Update-Installed.cmd` |

Both workflows preserve your recordings and settings (and never force-close an active recording):
- **Option A (source mode)** stores gitignored `settings.json` and the default `Meetings\` folder inside the repository checkout; `Update.cmd` leaves them untouched.
- **Option B (installed `.exe`)** stores `settings.json` and the default `Meetings\` folder under `%LOCALAPPDATA%\MeetingScribe`; `packaging\Update-Installed.cmd` and the NSIS installer leave them untouched.

---

## Option A (fastest — ~2 seconds): Running from source

Use this option if you run MeetingScribe directly from a local Git checkout.

### One-time setup

1. Clone or open your `MeetingScribe` repository folder on Windows (with 64-bit Python 3.12 + Tcl/Tk and Git for Windows installed).
2. Double-click `Setup.cmd`.
   - Creates `.venv`, installs `requirements.txt`, checks Tk, and downloads the local speech models into `models/`.
3. Launch the app anytime with `Start MeetingScribe.cmd`.

### Updating in place anytime

1. Finish any recording or transcription and close MeetingScribe.
2. Double-click `Update.cmd` in the repository root.

What `Update.cmd` / `Update.ps1` does:
- Refuses to update while MeetingScribe is running (`MeetingScribe.exe` or Python running `app.py`) — it never force-kills an active recording.
- Verifies Git is available and your working tree is clean on `main` (refuses dirty trees and never runs `git reset --hard` or `git clean`).
- Pulls updates safely with `git fetch origin` and `git pull --ff-only origin <branch>`.
- Hashes `requirements.txt` against `.venv\.meetingscribe-req-sha256` and skips `pip install` when dependencies have not changed.
- Checks `models_ready()` and skips `setup_models.py` when local models are already present.
- Launches `Start MeetingScribe.cmd` when finished.

### Advanced source-update options

Run `Update.ps1` directly from PowerShell if you want custom options:

```powershell
# Update without automatically launching the app
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Update.ps1 -NoLaunch

# Force reinstalling requirements.txt into .venv
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Update.ps1 -ForceReinstall

# Fast-forward a specific branch instead of main
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Update.ps1 -Branch main
```

Supported `Update.ps1` parameters: `-Branch`, `-Remote`, `-PythonPath`, `-ForceReinstall`, `-NoLaunch` (you can also pass these flags directly to `Update.cmd`).

---

## Option B (installed taskbar / Start Menu app): Updating the `.exe` in place

Use this option if you want to update your installed `%LOCALAPPDATA%\Programs\MeetingScribe\MeetingScribe.exe` (and taskbar/Start Menu shortcuts) from updated `main`.

For a prebuilt release, use the [installer download and checksum instructions](../README.md#install). This local rebuild helper follows the Windows recipe in [PREVIEW-BUILD.md](PREVIEW-BUILD.md) and [packaging/BUILD.md](../packaging/BUILD.md).

### Prerequisites

1. **Git checkout** of `MeetingScribe` on Windows x64.
2. **Python 3.12 x64 `.venv`** with Tcl/Tk and runtime requirements (created by `Setup.cmd`), plus the packaging tools `pyinstaller` and `pefile`:
   ```powershell
   & ".\.venv\Scripts\python.exe" -m pip install pyinstaller pefile
   ```
3. **NSIS 3.x** installed (`makensis.exe` on `PATH` or in standard `Program Files (x86)\NSIS`, `Program Files\NSIS`, or `%LOCALAPPDATA%\Programs\NSIS`).
4. **Validated local speech models** — you do **not** need to re-download ~2 GB of models if you already have them. `packaging\Build-Update.ps1` auto-discovers validated models in this order:
   1. Explicit `-ModelsDir` parameter (if passed)
   2. Repository `models\` folder
   3. Existing installed app folder (`InstallDir` from `HKCU\Software\MeetingScribe`, or default `%LOCALAPPDATA%\Programs\MeetingScribe\models`)

### Updating the installed app in place

1. Finish any recording or transcription and close MeetingScribe completely.
2. Double-click `packaging\Update-Installed.cmd`.
   - With no arguments, `Update-Installed.cmd` runs `packaging\Build-Update.ps1 -Pull`.
3. Wait for the local build to finish, review the printed installer path and SHA-256 hashes, and step through the NSIS installer window when it opens.

What `packaging\Build-Update.ps1` does:
- **Refuses to run while `MeetingScribe.exe` is open** (checked before building and again before launching the installer; never force-closes the app).
- **Safe pull (`-Pull`)**: requires a clean working tree on the target branch (`main` by default) and uses `git fetch origin` + `git pull --ff-only`.
- **Isolated staging outside the repo**: creates a fresh temporary staging folder under `%TEMP%\MeetingScribe-Build-...` (or `-StageRoot`, validated to be strictly outside the Git checkout) and copies **only** `git ls-files` tracked files plus the 9 explicit model files required by `packaging/prepare_payload.py`. It never copies `.venv`, `Meetings`, `settings.json`, or untracked files, and leaves the repository working tree clean of generated `.nsh`, `build/`, or `dist/` outputs.
- **Verified payload checks**: runs PyInstaller with the staged `packaging/MeetingScribe.spec` (which strips copied MSVC runtimes and normalizes unsigned staged NumPy import names), then runs the staged `packaging/prepare_payload.py` (which enforces model SHA-256 hashes and rejects PyAV/FFmpeg codecs and copied MSVC runtime DLLs).
- **Local installer output outside the repo**: compiles the staged `packaging/installer.nsi` into `%LOCALAPPDATA%\MeetingScribe\Builds\` (or `-OutputDir`, also validated outside the repo), prints the installer and `MeetingScribe.exe` SHA-256 hashes, and launches the installer interactively.

### Preserved user data

Installing the rebuilt `.exe` in place updates the program files under `%LOCALAPPDATA%\Programs\MeetingScribe` while preserving:
- Settings: `%LOCALAPPDATA%\MeetingScribe`
- Default recordings and transcripts: `%LOCALAPPDATA%\MeetingScribe\Meetings`
- Any custom recording folder you configured in the app

### Advanced packaging-update options

Run `packaging\Build-Update.ps1` directly from PowerShell (or pass flags to `packaging\Update-Installed.cmd`):

```powershell
# Build from the current local checkout without pulling, and do not launch the installer
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\packaging\Build-Update.ps1 -BuildOnly

# Pull clean main, build, keep the staging directory for inspection, and do not launch
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\packaging\Build-Update.ps1 -Pull -BuildOnly -KeepStaging

# Specify custom external staging, output, model cache, or NSIS paths
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\packaging\Build-Update.ps1 `
    -ModelsDir "D:\Caches\MeetingScribe-Models" `
    -StageRoot "D:\Temp" `
    -OutputDir "D:\Builds\MeetingScribe" `
    -MakeNsisPath "C:\Program Files (x86)\NSIS\makensis.exe"
```

Supported `Build-Update.ps1` parameters: `-Pull`, `-Branch`, `-BuildOnly`, `-KeepStaging`, `-PythonPath`, `-ModelsDir`, `-StageRoot`, `-OutputDir`, `-PreviousPayload`, `-MakeNsisPath`.

---

## Local boundaries and manual verification

- **100% local recording and transcription**: these update helpers do not add cloud APIs, telemetry, background auto-updaters, or external messaging.
- **No automatic publishing or signing**: `Build-Update.ps1` creates an **unsigned** installer locally on your PC. It never uploads artifacts, creates releases, generates fake certificates, or claims license clearance.
- **Network use during updates**: network access is used only when pulling from GitHub (`git fetch`/`git pull`), installing changed Python dependencies, downloading missing local models, or when the NSIS installer fetches a missing Microsoft Visual C++ runtime directly from Microsoft's signed endpoint.
- **What still requires manual Windows verification**: automated unit tests on Linux/CI validate script safety checks and repository boundaries, but live Windows PowerShell execution, PyInstaller bundling, NSIS compilation, fresh/in-place installation, and real headset/meeting-app recording behavior must still be verified manually on Windows 11 x64. See [PREVIEW-BUILD.md](PREVIEW-BUILD.md) and [ROADMAP.md](ROADMAP.md) before distributing any build to others.
