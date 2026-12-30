# MeetingScribe

MeetingScribe 1.3.0 records your microphone and the selected Windows playback device, transcribes English speech locally, and lets you correct speaker names and text before exporting to Word or plain text. It captures the audio device directly, so it works without a meeting bot or a Teams integration.

Recording and transcription run on your PC. MeetingScribe saves audio and transcripts locally and does not upload meeting content. The microphone records independently of your meeting app’s mute setting, and playback capture can include notifications and other apps. Choose a local folder if you want to keep recordings out of a sync service. See the [privacy guide](docs/PRIVACY.md) for storage, retention and network use.

## Requirements

The target is Windows 11 x64 with a microphone and a playback device. Transcription runs on the CPU. Allow space for the models, application, and saved audio. Windows on ARM and other Windows configurations need further validation.

## Install

### A. Windows installer

1. Download the versioned `MeetingScribe-Setup-*.exe` and `SHA256SUMS.txt` from [GitHub Releases](https://github.com/millibus/MeetingScribe/releases) once the release is available.
2. In PowerShell, run the following in the download folder and substitute the actual installer filename. Compare the hash with the entry for that file in `SHA256SUMS.txt`. Run the installer only if it matches.

   ```powershell
   Get-FileHash -Algorithm SHA256 -LiteralPath '.\MeetingScribe-Setup-<version>-<commit>.exe'
   ```

3. Run the installer and launch MeetingScribe from the Start menu. The installer is unsigned, so Windows SmartScreen can show **Unknown publisher**. The installer includes the local models. If necessary, setup downloads the Visual C++ runtime from Microsoft and may request administrator approval.

### B. Run from source

1. Install Git for Windows and 64-bit Python 3.12 with Tcl/Tk. Clone this repository.
2. Run `Setup.cmd` from the checkout. It creates a virtual environment, installs the dependencies, and downloads and validates the pinned speech models. Setup needs internet access.
3. Open `Start MeetingScribe.cmd`.

## Update

Finish recording or processing and close MeetingScribe. For the installed app, download and verify the newer release installer and run it in place. For a Git checkout, run `Update.cmd` on a clean `main` branch. See [Windows update options](docs/WINDOWS-UPDATE.md) for the local rebuild and update helpers.

## Contribute

See [CONTRIBUTING.md](CONTRIBUTING.md) for the PR workflow, [TESTING.md](docs/TESTING.md) for synthetic tests, and [SECURITY.md](SECURITY.md) for private security reporting. Keep recordings, transcripts, logs and personal paths out of reports.

MeetingScribe source is available under [MIT + No Claude (see LICENSE.txt)](LICENSE.txt). Dependencies and model files retain their own terms. See the [third-party notices](packaging/THIRD-PARTY-NOTICES.txt).
