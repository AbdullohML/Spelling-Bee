# T10 release verification

**Status: blocked. Do not release.** The automated results below do not establish the manual release checks or redistribution rights.

## Candidate and automated evidence

- Candidate source commit: `834d416da677ea57e7a675a428de932160e2b31d` (T09). [Windows CI run 51340529489](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51340529489) succeeded on 2026-12-23, on Windows Server 2025 x64. It ran tests before building and checked the frozen app, portable ZIP, silent install, seed, launch and uninstall, offline PCM generation, and required artifact paths. No physical display or audible output was checked.
- CI artifact: `spelling-bee-windows-x64`, ID `17664064878`, archive SHA-256 `95b2fa78d60037d596c4ca0e24afeae639d51d099386c8d5d401ab4e35b1bde3`, expires 2027-03-23. It is expected to contain `SpellingBee-Windows-x64.zip`, `SpellingBee-Setup.exe`, `SHA256SUMS.txt`, application and eSpeak NG source archives, and notices. CI generated the individual hashes; they have not yet been independently verified here. Keep the exact artifacts and sources available for the duration of distribution.
- Ubuntu Python 3.13.9: `QT_QPA_PLATFORM=offscreen LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libbrotlicommon.so.1 .venv/bin/python -m pytest -q` passed 95 tests; `.venv/bin/python -m pip check` passed. Headless tests and test doubles do not verify real Windows devices, audio quality, or projection.
- An English voice and display were not assessed on the CI runner. Record actual OS build, account type, display configuration, installed voice, date and tester for each manual run below.

## Required manual checks

Run each scenario on clean standard-user Windows 10 and Windows 11 x64 installations, without Python, developer tools or system eSpeak. Disconnect networking before installing. Use the same candidate artifacts and record their individual hashes, results and evidence for each system. Both columns are **not run**.

| Scenario | Windows 10 | Windows 11 |
|---|---|---|
| Verify checksums; install, Start shortcut, portable launch, Cyrillic account/path and seed counts | Not run | Not run |
| Offline native English voice and fallback for a new word; listen for clarity, stress, replay, speed, overrides, responsiveness and missing-device errors | Not run | Not run |
| CRUD, search/filter and CSV round trip with Cyrillic; invalid hints; review seed record | Not run | Not run |
| Single screen and extended projector with mixed DPI; glyphs, longest hints, privacy, reveals, loss and reopen | Not run | Not run |
| Competition: replacement, rapid input, elimination, cross-round undo, all outcomes, shortages, end and cancel | Not run | Not run |
| Force-stop during play and results; exact recovery, hidden hints, consumed words and undo | Not run | Not run |
| Upgrade edited profile, uninstall and reinstall offline; retain words, deletions, overrides, settings and session | Not run | Not run |
| Inspect release notices, source availability and artifacts; confirm no unresolved release defects | Not run | Not run |

## Outstanding release evidence

- Obtain access to both target Windows versions, standard-user accounts, speakers, extended projector and an English speaker. Record results in the table for the exact candidate; rerun affected checks after any rebuild.
- The T05 README reports review of 32 Easy, 30 Medium and 30 Hard entries, but the full row-by-row editorial record and reviewer details were not located. Obtain or complete that review, including tricky pronunciation and Russian text.
- Complete the redistribution audit of the actual packages: applicable license texts and upstream notices for Qt/PySide6, eSpeak NG and bundled dependencies; matching source availability, replacement instructions and user rights; Python, PyInstaller, codecs, runtime DLLs and Inno Setup terms. The existing third-party notice expressly leaves source offers and obligations for review. Passing CI only checks selected files exist; it is not a licensing approval.
- Verify individual `SHA256SUMS.txt` entries against the downloaded artifacts and inspect their contents. `gh run download 51340529489 --name spelling-bee-windows-x64 --dir /tmp/spelling-bee-t10-artifacts` did not finish and a retry timed out after 45 seconds on 2026-12-23. Restore artifact download access and repeat. The GitHub artifact is subject to expiration, so retain matching source and release files durably before distribution.
