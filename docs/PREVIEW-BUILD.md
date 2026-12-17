# Windows installer recipe and verification

Use Windows x64 Python 3.12 with Tk, PyInstaller, pefile, the runtime requirements and validated local models. Work from a committed source revision. [Build-Update.ps1](../packaging/Build-Update.ps1) automates steps 1–4. Record the resolved environment; requirements.txt alone is not a complete hash-locked dependency lockfile.

1. Copy only Git-tracked source into an empty staging source folder. Copy the explicit model files required by packaging/prepare_payload.py from the validated local model cache. Do not copy settings, meeting folders or diagnostic logs. Keep output/build folders outside the source checkout.
2. Run `python -m PyInstaller --noconfirm --clean --distpath <stage>/dist --workpath <stage>/build <stage>/source/packaging/MeetingScribe.spec`. The spec excludes PyAV and copied MSVC runtimes; it normalizes wheel-renamed Microsoft import references in unsigned staged NumPy binaries. The original environment is not modified. The change manifest preserves exact before/after hashes.
3. Run `python <stage>/source/packaging/prepare_payload.py <stage>/dist/MeetingScribe <previous-immutable-payload>`. The last argument is optional for a fresh release. It creates version, uninstall and obsolete-file NSIS include files, verifies model hashes and refuses codecs/copied runtime DLLs. The previous payload is an immutable built application, never a user recording directory.
4. Compile the NSIS installer with PAYLOAD and OUTPUT definitions using the staged installer.nsi. No extracted VCLibs or redist installer is added. The recipient's setup obtains a missing prerequisite from the signed Microsoft endpoint and opens Microsoft's own setup.
5. Inspect all native payload architectures/imports and record hashes. Run frozen startup, synthetic final inference, speaker-name transfer and live worker checks with no actual recording devices. Verify no PyAV is loaded and that original synthetic WAV hashes are unchanged.
6. Test a fresh installation in a disposable destination and a closed-app update. Verify installed executable/model hashes, startup, settings preservation, removed obsolete files and failed-prerequisite behavior. Never force-close an active meeting to update.
7. Run repository-boundary checks, review source and meaningful tests, push a feature branch and merge through a passing PR. Follow the [public launch checklist](PUBLIC-LAUNCH.md) for review and distribution.

Hardware, performance, accessibility, signing and third-party redistribution review remain separate release gates.

Sources: [SciPy polyphase resampling](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample_poly.html), [Microsoft runtime deployment](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170). The runtime prerequisite avoids redistributing the previously extracted Microsoft binaries; it does not imply a license entitlement for an unrelated Microsoft redistribution scheme.
