# Spelling Bee

**Planning stage.** This repository contains the implementation plan only. There is no runnable app, installer, word pack or build workflow yet. This README owns scope, decisions, acceptance criteria and progress. [Design](docs/DESIGN.md) defines the contracts and screens. [Agent instructions](AGENTS.md) explain how to complete one task.

Build an offline English spelling competition for children. A teacher runs it on a Windows 10 (1809+) or Windows 11 x64 PC, with an optional projector. Installation and play need no development tools, GPU, administrator setup, accounts, downloads, keys or online services. Only development and CI may use the network.

## Release scope

| Area | Teacher experience |
|---|---|
| Home | Start competition, Word administration, Settings, Exit. Offer recovery before starting another game. |
| Setup | Set competitor count, edit numbered default names, set round count and each difficulty, pick a student display. See word shortages before starting. |
| Judge | See the answer, difficulty and all hints. Play or replay English audio, independently show and hide each hint, judge manually, replace a word, undo the last decision, track progress and both rosters. Confirm early end or cancellation. |
| Student | Show round, competitor, remaining count and only the revealed English definition, Russian translation and Russian example. Never expose the answer or its spelling. Support fullscreen on an extended display and two windowed views for rehearsal. |
| Word administration | Search, filter, add, edit, preview audio, delete with confirmation, import and export UTF-8 CSV. Validate all fields, duplicates and hint safety. Ship at least 30 reviewed entries **each** for Easy, Medium and Hard. |
| Settings and continuity | Preview voice, set supported speech speed and preferred display. Persist locally. Resume after a crash. Preserve data through uninstall, update and reinstall. |

**Optional after release** — extra tie-break rounds, additional difficulty management and more elaborate voice choices. Shared results, offline fallback and simple WAV overrides are in scope. Exclude microphone access, automated judging, telemetry, cloud sync and decorative animation.

## Rules and edge cases

1. Require at least two competitors. Reject a single registration with an explanation. Preserve roster order. For each level require at least `competitors × rounds at that level` distinct available words. For 5 players and Easy/Hard/Easy require 10 Easy and 5 Hard. Show the deficit per level. This covers everyone passing with no replacements.
2. Shuffle each level once per competition. Deal without replacement. Each round starts with the survivors of the previous one. Each starter gets one **judged** turn. Correct qualifies, incorrect eliminates immediately. Remaining means qualified plus still to answer.
3. Finish the round before counting winners. A sole pending player still has to spell. This resolves the ambiguity between immediate victory and the possibility that everyone misses. With A and B, A missing leaves B to try. If B misses, report **no winner**. If B passes, B wins and unused rounds are skipped.
4. At the boundary, zero qualifiers means no winner, one wins, multiple advance in order or share the result as finalists after the last round. Never pick a random winner. Early End reports incomplete standings without awarding a win. Cancel abandons the session.
5. Replace consumes the exposed word without penalty and draws at the same level. Refuse if it would use a word reserved for a possible later turn. Undo restores the exact pre-decision turn, including across rounds and from provisional results. Never recycle abandoned draws. A genuine shortage after undo pauses for additional words. See [transitions](docs/DESIGN.md#competition-model).
6. Reset all hints on every assignment, restore and display reopen. Reject stale or repeated actions. Student close pauses play and offers Reopen. Crash recovery uses the last committed state, with hints hidden and sound stopped.

## Technical decisions

One Python process runs a Qt Widgets event loop. A controller applies pure competition transitions, commits to SQLite, then sends separate views to judge and student. Audio is asynchronous. This keeps judging testable without windows and removes timing dependencies between two copies of the game. No server, ORM, dependency injection framework or separate UI process.

| Baseline to lock in T01 | Decision and compatibility evidence |
|---|---|
| Standard [CPython 3.13.14 x64](https://www.python.org/downloads/release/python-31314/) for CI, 3.13.x locally | Standard library provides SQLite, CSV, JSON, Unicode and paths. Use a normal GIL build. |
| [PySide6 6.10.3](https://pypi.org/project/PySide6/6.10.3/) | Native widgets, screen APIs and [Addons](https://pypi.org/project/PySide6-Addons/6.10.3/) for speech and audio. Match Essentials, Addons and shiboken6 exactly. CPython 3.9–3.14 metadata, Linux and Windows x64 wheels. [Qt target matrix](https://doc.qt.io/qt-6.10/supported-platforms.html) sets the Windows floor. |
| [pytest 8.4.2](https://pypi.org/project/pytest/8.4.2/) and [pytest-qt 4.5.0](https://pypi.org/project/pytest-qt/4.5.0/) | Python 3.9+ and PySide6 event-loop tests. Select `qt_api = pyside6`. |
| [Qt native speech](https://doc.qt.io/qt-6/qttexttospeech-engines.html) plus [eSpeak NG 1.52.0](https://github.com/espeak-ng/espeak-ng/releases/tag/1.52.0) | Prefer an installed local English Windows voice. Bundle a separate CPU synthesizer for machines lacking one. [Audio and redistribution](docs/DESIGN.md#audio-and-redistribution) covers Piper, licenses and packaging. |
| [PyInstaller 6.21.0](https://pypi.org/project/pyinstaller/6.21.0/) and [Inno Setup 6.7.4](https://jrsoftware.org/isdl.php) | CPython 3.13 supported. A [one-folder build](https://pyinstaller.org/en/stable/operating-mode.html) simplifies native plugin inspection and startup. One setup EXE installs that complete folder. |
| [GitHub Actions windows-2025 x64](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) | Run native tests and build on Windows. A hosted server image cannot certify classroom devices. |

These are compatible targets by published requirements. Clean resolution, frozen plugins and real device behavior still require T01, T04, T09 and T10. Check for necessary security fixes when locking. Record version changes and rerun affected checks.

## Proposed repository

```text
README.md                   scope, implementation queue, release gates
AGENTS.md                   working agreement
docs/DESIGN.md              contracts, screens, examples
pyproject.toml              pytest settings and project metadata
requirements/               direct pins and hashed platform locks
spelling_bee/
  __init__.py  __main__.py  app.py       entry point, paths, wiring
  models.py    rules.py     views.py     pure records, transitions, projections
  words.py     csv_io.py                 shared validation and interchange
  storage.py   controller.py             SQLite and session coordination
  audio.py                               speech and WAV playback
  ui/                                    home, setup, settings, admin,
                                         judge, student, results, theme
  resources/words.csv                    reviewed starter pack
tests/                      unit, integration, Qt and packaging smoke tests
packaging/                  spec, .iss, native dependency manifest and notices
.github/workflows/windows.yml
```

Use a root package so `python -m spelling_bee` works from the checkout. Keep build outputs, environments, local data and downloaded binaries out of Git.

## Development on Ubuntu

Inspection at planning time found an empty Git main branch on Ubuntu 26.04.1 x86-64 with VS Code, Git 2.53, Anaconda Python 3.13.9, SQLite 3.51, pytest 8.4.2 and PySide6 6.9.2. System Python is 3.14.4. The active PySide6 lacks importable QtTextToSpeech and QtMultimedia. PyInstaller, pytest-qt, Inno Setup and espeak-ng were absent. Avoid mixing system, Conda and pip Qt plugins.

**After T01**, use a clean 3.13 interpreter and select `.venv/bin/python` in VS Code. Install Ubuntu's `espeak-ng` package for local fallback checks in T04. Use the desktop session for interactive tests.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements/linux.lock
python -m pip check
python -m pytest -q
python -m spelling_bee
```

For headless tests use `QT_QPA_PLATFORM=offscreen python -m pytest -q`. Use temporary data roots in every test. If the desktop backend cannot load, inspect `QT_DEBUG_PLUGINS=1` output for missing system libraries or foreign Qt paths. Linux verifies development behavior only.

On this Ubuntu host, the Conda interpreter's Brotli library conflicts with the system one when importing Qt speech. For the isolated 3.13 environment, prepend `LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libbrotlicommon.so.1` to local test or launch commands. This is a development-host workaround. Windows builds do not use it.

For the T11 neural voice on Ubuntu x64, stage the pinned runtime and voice once with `.venv/bin/python packaging/prepare_piper.py`. Run with `SPELLING_BEE_PIPER_DIR="$PWD/build/piper" LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libbrotlicommon.so.1 .venv/bin/python -m spelling_bee`. Staging requires internet; speech itself runs offline. The Windows build bundles the runtime and model.

## Implementation queue

Assign a single ready row per session. Effort means focused engineering hours, excluding downloads, CI queues and arranging reviewers or hardware. All rows are required. P0 identifies early integration risks and core functionality. P1 completes distribution and verification.

**GitHub workflow** — Give each task its own commit on `main`, including its code, tests and README progress update. Start the subject with the task ID, for example `T02 Implement competition rules and safe views`. Push each task to `origin/main` and verify the commit on GitHub before moving on. If acceptance depends on Windows CI, push with IN PROGRESS, check the run for that commit, then push the evidence and DONE status in a follow-up commit with the same ID.

| ID | Task | Dependencies | Priority | Estimated effort | Status |
|----|------|--------------|----------|------------------|--------|
| T01 | Bootstrap and Windows probe | None | P0 | 1–2 h | DONE |
| T02 | Competition rules and safe views | T01 | P0 | 2–3 h | DONE |
| T03 | SQLite, word validation and CSV | T02 | P0 | 2–3 h | DONE |
| T04 | Offline audio and frozen probe | T01 | P0 | 1–2 h | DONE |
| T05 | Starter pack and administration | T03, T04 | P0 | 2–3 h | DONE |
| T06 | Session controller and recovery | T03, T04 | P0 | 1–2 h | DONE |
| T07 | Home, settings and setup | T05, T06 | P0 | 1–2 h | DONE |
| T08 | Live windows and results | T07 | P0 | 2–3 h | DONE |
| T09 | Windows bundle and installer | T08 | P1 | 1–2 h | DONE |
| T10 | Release verification | T09 | P1 | 2–4 h | BLOCKED |
| T11 | Natural offline pronunciation | T04, T09 | P1 | 4–8 h | BLOCKED |

Budget **15–26 focused hours**. Aim for a working competition within two focused days. Editorial review, packaging fixes and Windows hardware checks may extend release. T04 can start directly after T01 to surface audio risks early. Do not shorten the release checklist to meet an estimate.

### T01 · Bootstrap and Windows probe

- **Build** the proposed package shell, `app.py`, `pyproject.toml`, `requirements/`, `.gitignore`, `tests/test_startup.py` and `windows.yml`. Define stable app identity, injectable data root, resource lookup and a minimal window that opens and closes. Establish the interface names in [Design](docs/DESIGN.md#module-contracts). Avoid empty service stubs.
- **Test** clean installs and `pip check`, import Widgets, Multimedia and TextToSpeech, and open/close via qtbot. Run pytest on Windows pushes, pull requests and manual dispatch. Log versions and available speech engines without requiring hardware.
- **Accept** when Ubuntu and Windows smoke tests pass with pinned environments and no files written into the installation tree. Record the run.

**Verification, 2026-12-17** — Clean Python 3.13.9 venv installed `requirements/linux.lock` with hashes. `python -m pip check` passed. Three startup tests passed on Ubuntu with `QT_QPA_PLATFORM=offscreen` and the documented host Brotli preload. Qt Widgets, Multimedia and TextToSpeech imported, and local engines were `speechd` and `mock`. [Windows smoke run 50069582058](https://github.com/AbdullohML/Spelling-Bee/actions/runs/50069582058) passed on commit `3a2a38d`, including locked installation, `pip check`, Qt imports and pytest. Data path test confirmed that startup creates no profile or package files. Actual audio output and installed Windows voices belong to T04 and T10.

### T02 · Competition rules and safe views

- **Build** `models.py`, `rules.py`, `views.py` and pure hint checks in `words.py`. Implement [the state model](docs/DESIGN.md#competition-model), injected shuffle, capacity, replacement, shortage, one undo and separate immutable projections.
- **Test** `tests/test_rules.py` and `test_views.py` against every [scenario](docs/DESIGN.md#test-vectors), input immutability and randomized runs with fixed seeds. Assert pool accounting and illegal action rejection after every step.
- **Accept** when all terminal outcomes and cross-round undo work without Qt or disk and no student payload contains private fields or unsafe hints.

**Verification, 2026-12-17** — Ubuntu full suite passed with 35 tests in the pinned 3.13 venv using the documented Qt host workaround. Tests cover setup, capacity, terminal outcomes, cross-round undo, consumed words, shortage refill, replacement reserve, all hint combinations, unsafe projections and seeded random games. [Windows run 50071398121](https://github.com/AbdullohML/Spelling-Bee/actions/runs/50071398121) passed on `a475795`. The controller in T06 will validate hints against the current Word before it dispatches SetHint.

### T03 · SQLite, word validation and CSV

- **Build** `storage.py`, `csv_io.py`, remaining `words.py` validation and versioned session serialization. Follow [storage](docs/DESIGN.md#storage-and-interchange). Accept a seed source for first creation. Use fixtures until T05.
- **Test** `test_storage.py` and `test_csv.py` with temporary files. Cover CRUD, filtering, duplicate edits, malformed and BOM CSV, quoted Cyrillic round trips, rollback, migration backups, one-time seed, settings and complete snapshot reload including undo.
- **Accept** when reopening preserves edits even after deleting every word, failed imports leave zero changes and bad saves cannot replace good state.

**Verification, 2026-12-23** — Ubuntu full suite passed with 47 tests and `pip check`. Tests cover CRUD, search including Cyrillic case folding, duplicate edits, atomic batches and refills, first-run seeding, empty-profile reopen without reseeding, schema backup and newer-schema rejection, settings, revision conflicts, complete snapshot recovery, BOM/UTF-8 quoted CSV, invalid rows and atomic export. [Windows run 51306590811](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51306590811) passed on commit `6a1e98b`. During that run a test exposed a Windows-only SQLite file lock because a test transaction context did not close its connection; the test now closes every handle explicitly. The storage implementation uses SQLite's backup API, and the backup/migration behavior is covered by tests.

### T04 · Offline audio and frozen probe

- **Build** `audio.py`, native asset pins and notices in `packaging/`, and a narrow Windows CI probe. Use [audio contracts](docs/DESIGN.md#audio-and-redistribution). Prove the standalone fallback from a staged directory before integrating the UI.
- **Test** `test_audio.py` for voice selection, missing voice, speed, override precedence, timeout, replay and stale callbacks with doubles. Also freeze a probe on Windows after tests, enumerate plugins and generate real nonempty PCM for an arbitrary new word with native voices disabled.
- **Accept** when Qt stays responsive, packaged offline synthesis works without a system eSpeak installation, and license/source inputs are accounted for. Track audible quality separately in T10.

T04 uses Qt's installed English voice when available, then eSpeak NG 1.52.0. The frozen `AudioProbe.exe` forces the bundled fallback, speaks an arbitrary test word and checks the generated WAV. CI verifies the MSI checksum before extracting it with the checksum-pinned `lessmsi` tool, then retains the matching upstream source archive and notice with the probe artifact.

**Verification, 2026-12-23** — Ubuntu full suite passed with 59 tests using the pinned Python 3.13 venv, `QT_QPA_PLATFORM=offscreen` and the documented Brotli preload. [Windows run 51316705594](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51316705594) passed on `3081ed5`: locked dependency install, `pip check`, full pytest suite, both pinned checksums, MSI extraction, one-file freeze and standalone fallback synthesis of an arbitrary word into nonempty PCM with native speech disabled. Audio playback quality on classroom hardware remains part of T10.

### T05 · Starter pack and administration

- **Build** `resources/words.csv` and `ui/admin.py`. Wire first-run seeding, search, level filter, CRUD, confirmed deletion, CSV preview/errors/export, WAV attachment and playback. Reuse the editor for shortage recovery.
- **Test** `test_seed.py` and `test_admin.py`. Count valid unique entries by level, scan every hint, verify no reseeding, edit/delete confirmation, search, preview and CSV errors. Review all rows for child-appropriate difficulty, accurate meaning and natural Russian.
- **Accept** when a fresh profile has ≥30 reviewed words per level, a teacher can manage them through the UI and a round trip into an empty catalog preserves text. Record editorial review.

**Verification, 2026-12-23** — The reviewed starter catalog contains 32 Easy, 30 Medium and 30 Hard entries; every row passes shared validation and hint-safety checks. Tests cover one-time seeding, search/filter, add/edit/delete confirmation, WAV attach/remove/preview routing, CSV errors and round-tripping into an empty profile. The pinned Python 3.13 Ubuntu suite passed with 66 tests and `pip check`; the built wheel contains `spelling_bee/resources/words.csv`. [Windows run 51321833418](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51321833418) passed on `e4713c4`, including the full suite and frozen offline audio probe.

### T06 · Session controller and recovery

- **Build** `controller.py` and session wiring in `app.py`. Own one state, enforce action revisions, save before publish, stop audio on turn changes and support resume, discard, end, cancel, results acknowledgment and shortage refill.
- **Test** `test_controller.py` with real temporary SQLite and a fake speaker. Inject write failures, repeated signals, stale revisions, process recreation, a second launch, interrupted results and undo after resume.
- **Accept** when both observers see the same committed revision, a failed save never advances play and reopening restores the exact turn with private hints.

**Verification, 2026-12-23** — Controller tests use real temporary SQLite profiles and a fake speaker. They cover commit-before-publish, safe student projections, duplicate/stale revisions, injected write failure, external conflict reload, process recreation with hints hidden, undo after restored results, atomic shortage refill, end/cancel/finish, second launch rejection and profile locks. The pinned Python 3.13 Ubuntu suite passed with 75 tests and `pip check`. [Windows run 51324652885](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51324652885) passed on `055bb11`, including the full test suite and frozen offline audio probe. Home navigation and its recovery prompt are implemented in T07.

### T07 · Home, settings and setup

- **Build** `ui/home.py`, `settings.py`, `setup.py`, `theme.py` and navigation in `app.py`. Follow [screens](docs/DESIGN.md#screens-and-interaction). Wire administration, voice test, availability, display choices, resume and confirmed discard. Hand committed sessions to a single live-view entry point.
- **Test** `test_setup.py` with qtbot and simulated screen lists. Cover form resizing, defaults, invalid names/counts, repeated levels, missing display, saved preferences and double Start.
- **Accept** when all home routes work and Start or Resume yields exactly one valid persisted session to a test observer. T08 supplies the live windows.

**Verification, 2026-12-23** — The pinned Python 3.13 Ubuntu suite passed with 85 tests; `pip check` and `git diff --check` passed. Qt tests cover home routes, administration return, preferences and voice selection, setup defaults and resizing, invalid/shortage states, saved/missing displays, and exactly-once Start/Resume with persisted sessions. [Windows run 51328972942](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51328972942) passed on `b24dd6b`, including the full suite, native bootstrap and frozen offline audio probe. Display hardware and projection rehearsal remain in T08/T10.

### T08 · Live windows and results

- **Build** `ui/live.py`, `ui/judge.py`, `ui/student.py`, `ui/results.py` and connect T07's entry point. Complete placement, fullscreen, keyboard controls, input protection, independent reveals, both rosters, display loss, shortage, undo and confirmed exits.
- **Test** `test_live.py` drives both real widgets through an entire game with fake audio. Check all eight hint combinations, reset, accessibility text, double clicks, held keys, cross-round undo, final undo, close/reopen, disconnect, recovery, end and cancel.
- **Accept** when a single-monitor rehearsal runs from home to results and back, all state changes agree across views and no answer leaks. Physical projection is verified in T10.

**Verification, 2026-12-23** — The pinned Python 3.13 Ubuntu suite passed with 94 tests; `pip check` and `git diff --check` passed. Nine live Qt tests cover all hint combinations, hidden accessibility text, duplicate/held input, keyboard controls, both rosters, cross-round and final undo, display loss/reopen, shortage refill, save/reopen, all result outcomes, end/cancel, and Home return. [Windows run 51333746856](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51333746856) passed on `33372bc`, including the full suite and frozen audio probe. Physical projector placement and mirrored-display checks remain for T10.

### T09 · Windows bundle and installer

- **Build** `packaging/SpellingBee.spec`, `packaging/SpellingBee.iss`, notices/source distribution and the final workflow. Replace probe-only packaging with the real executable. Follow [build instructions](#windows-build-and-installation).
- **Test** on the Windows runner from an unrelated working directory with a disposable profile. Check bundled resources, seed, speech plugins, fallback PCM, settings reload, silent install, launch and uninstall. Fail on missing artifacts, missing notices or nonzero exit.
- **Accept** when a clean run tests before freezing and offers the complete standalone ZIP, setup EXE, checksums and required sources. Record run and commit.

**Verification, 2026-12-23** — Ubuntu full suite passed with 95 tests, `pip check`, workflow YAML parsing and `git diff --check`. [Windows application and installer run 51339609987](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51339609987) passed on `61713f1`: locked install, full tests, verified eSpeak NG/lessmsi/Inno inputs, one-folder freeze and offline PCM, extracted ZIP self-test, silent install, normal launch and 90-word profile seed outside the install directory, uninstall with profile retained, and required notices/source artifacts. Clean Windows 10/11 devices and classroom audio/display checks remain in T10.

**Installer discovery, 2026-12-23** — A user had difficulty finding the installed application and subsequently located it. The installer now creates a desktop shortcut and offers to launch the app after setup. [Windows run 51362365073](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51362365073) passed on `a71fb79`: default per-user installation, Start menu and desktop shortcut targets, a home window using the Windows Qt platform, and uninstall with the profile retained. The new installer has not yet been checked on the user's Windows computer.

### T10 · Release verification

- **Run** the full automated suite and [checklist](#release-checklist) on the exact T09 artifacts. Record results in `docs/RELEASE-CHECK.md` with build hash, OS, display, voice, date and evidence. Update user instructions for actual artifact names.
- **Test** every manual scenario on real target systems. Add regression tests alongside any corrections and rebuild/retest affected artifacts.
- **Accept** only after all required checks pass, including editorial, licensing, offline audio and both Windows versions. Record missing hardware or access as a blocker.

**Blocked, 2026-12-23** — The Ubuntu suite passed 95 tests and `pip check`. The exact T09 CI artifact and hosted Windows results are identified in [the release check](docs/RELEASE-CHECK.md). Clean offline Windows 10 and 11 systems, classroom audio and projection, editorial records and the redistribution audit still require verification. The artifact download also timed out; its individual files and hashes remain unchecked locally.

### T11 · Natural offline pronunciation

- **Build** CPU neural speech with selectable English voices and previews, bundled model and runtime on Windows, Ubuntu support, and eSpeak NG as emergency fallback. Preserve WAV overrides, speed, replay and responsive asynchronous speech.
- **Test** voice selection, persistence, preview, fallback, speed, replay, cancellation and failure paths; run real synthesis of new words offline on Ubuntu and in the frozen Windows installer. Review model and engine redistribution terms and retain corresponding source and notices.
- **Accept** when relevant tests pass, a clean Windows CI run produces and tests the installer with its bundled neural voice and fallback, model/runtime licenses are accounted for, and a human verifies pronunciation quality. T10 must assess the updated artifacts before release.

**Verification, 2026-12-23** — The Ubuntu full suite passed 100 tests, including real Piper synthesis and replay; the user judged an `unpredictable` sample suitable. [Windows run 51346318833](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51346318833) passed on `a865be3`, including the staged neural runtime, frozen neural and eSpeak PCM, installer and artifact upload. The selected model matches the voice author's public-domain file by SHA-256. **Blocked:** the archived Piper build fetched phonemizer source from an unpinned branch; the exact corresponding source and full dependency redistribution audit remain unverified. T10's physical Windows and release checks also remain open.

**Replay stability, 2026-12-23** — [Windows run 51367301073](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51367301073) intermittently aborted in the real Piper tests; the same crash was reproduced on Ubuntu during rapid replay. The audio service now reuses its Qt process and queues the latest request until cancellation finishes. Ubuntu passed 109 tests and five consecutive real-Piper regression runs (nine tests each). [Windows run 51370671171](https://github.com/AbdullohML/Spelling-Bee/actions/runs/51370671171) passed on `2a530ec`, including nine staged real-Piper tests, frozen speech checks, installer checks and artifact upload. The licensing blocker above remains open.

## Testing strategy

Run focused tests during each change, then `python -m pytest -q` before handoff. Pure tests own rule correctness. SQLite tests use fresh on-disk databases, close/reopen and deliberate failures. Qt tests drive widgets and wait for signals with timeouts. CI exercises the actual frozen package. No test may touch a teacher's profile. Doubles, generated audio bytes and headless runs cannot verify audible speech or projector behavior.

## Windows build and installation

Planned workflow on a clean `windows-2025` runner, also reproducible locally on Windows x64 with the same toolchain.

1. Check out the commit, select CPython 3.13.14 x64 and create a clean venv. Pin actions to reviewed full commit SHAs. Lock transitive packages and hashes per OS. Pin external installer URLs and SHA-256 values, verify before use, and log runner image and tool versions.
2. Install `requirements/windows.lock` with `python -m pip install --require-hashes -r requirements/windows.lock`. Run `python -m pip check` and `python -m pytest -q`. Stop on failure. Stage verified offline assets and Inno Setup at build time.
3. Run `python -m PyInstaller --clean --noconfirm packaging/SpellingBee.spec`. Use a windowed one-folder spec with a thin launcher importing the package. Include Python, SQLite, required runtime DLLs, Qt platform, speech and audio plugins, starter CSV, fallback and notices. Smoke-test `dist/SpellingBee/SpellingBee.exe --self-test` with a bounded timeout and exit code.
4. Run `ISCC.exe packaging/SpellingBee.iss`. Use stable AppId, x64, lowest privileges, per-user `{localappdata}\Programs\SpellingBee`, Start menu shortcut and standard uninstaller. Close running app before upgrade. Replace only managed program files. Never remove the data root.
5. Test installed files, then [upload artifacts](https://docs.github.com/en/actions/tutorials/store-and-share-data) named `SpellingBee-Windows-x64.zip` (entire dist folder), `SpellingBee-Setup.exe`, SHA-256 manifest and corresponding source archive(s). Keep durable source access with any distributed release. The executable runs without installed Python and requires its adjacent packaged files.

**For teachers once released** — run `SpellingBee-Setup.exe`, follow the prompts and choose Launch Spelling Bee at the end. Open it later from the desktop shortcut or Start. Choose Extend in Windows display settings before connecting students, then test the display and audio. For portable use, extract `SpellingBee-Windows-x64.zip` and open `SpellingBee/SpellingBee.exe`. To update, close the app and run the newer setup under the same account. Uninstall through Windows Settings → Apps. Local data remains available to that account.

## Release checklist

Use clean standard-user Windows 10 and 11 x64 systems without Python, developer tools or preinstalled eSpeak. Disconnect networking before installation. Record pass/fail for each build and OS.

- [ ] Verify checksums, install, launch from Start and run the extracted portable build. Check a Cyrillic account/path and first-run seed counts.
- [ ] Test a new word offline with an installed English voice and with no English voice available. Listen for clarity, correct stress, replay, speed and override behavior. Review tricky words and fallback quality with an English speaker. Check UI responsiveness and missing output device errors.
- [ ] Add, edit, search, filter, export and reimport Cyrillic data. Confirm invalid hints are rejected. Check the full seed review record.
- [ ] Rehearse on one screen. Then use an extended projector with mixed DPI, fullscreen and a rear-seat reader. Check Russian glyphs, longest hints, no private text, independent reveals, monitor loss and student reopen.
- [ ] Run a full competition including replacement, rapid clicks, eliminations, cross-round undo, winner, shared finish and no winner. Exercise insufficient supply, early end and cancel.
- [ ] Force-stop during play and at results. Relaunch and verify exact recovery, hidden hints, retained consumed words and working undo.
- [ ] Upgrade over an edited database, uninstall and reinstall offline. Verify custom words, deletions, overrides, settings and session survive. Confirm no program dependency is left for the teacher to install.
- [ ] Verify notices, source availability, artifact contents, recorded results and no unresolved release defects.

**Definition of done** — all ten rows satisfy their acceptance criteria with passing relevant tests, release checklist evidence matches the distributed binaries, and installation instructions reproduce the verified experience. A green CI run alone is insufficient.
