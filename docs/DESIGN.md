# Spelling Bee design

[README](../README.md) owns requirements, task order and release criteria. These contracts define how separately implemented parts fit together. Names here are planned interfaces. Keep them small and concrete.

## Module contracts

| Owner | Public surface and responsibility |
|---|---|
| `models.py` | Frozen dataclasses and enums. `Word(id, english, level_id, definition_en, translation_ru, example_ru, audio_key)`, `Player(id, name)`, `Config(players, round_levels)`, `Session`, `Outcome`, `Hint`. Use tuples for ordered collections. IDs are stable, never list positions from a widget. |
| `words.py` | `normalize(text) -> str`, `validate_word(fields, levels) -> WordDraft`, `safe_hint(answer, text) -> bool`. Pure checks reused by entry, CSV, seed and projection. |
| `rules.py` | `shortages(config, counts) -> deficits`, `start(config, ids_by_level, rng) -> Session`, `apply(session, action) -> Session`. Never mutate inputs. No Qt, clock, SQL, file access or global RNG. Raise a domain error on a rejected action. |
| `views.py` | `judge_view(session, current_word) -> JudgeView`, `student_view(session, current_word) -> StudentView`. Judge projections include standings and elimination rounds. Word may be absent outside play. Only judge projection may carry a Word. |
| `storage.py` | One `Store(data_root)` owns SQLite. `initialize(seed)`, `list_levels`, `list_words(query, level_id)`, `get_word`, `save_word`, `delete_word`, `insert_batch`, `ids_by_level`, `load_settings`, `save_settings`, `load_open`, `save_session(candidate, expected_revision, session_id=None)`, `discard_session(expected_revision, session_id)` and `refill_session(draft, expected_revision, session_id)`. `load_open` returns a `SavedSession` containing UUID, revision, saved UTC timestamp and pure session. Use transactions and typed records. |
| `csv_io.py` | `read_csv(path, levels, existing_keys) -> ImportReport` with valid drafts and row errors. `write_csv(path, words, levels)`. No dialogs or SQL. |
| `audio.py` | `Speaker(data_root, engine=None, espeak=None, voice="Auto", rate=0.0).play(text, wav_path=None, rate=None)`, `stop()`, `voices()`, `set_voice(name)`. The saved default rate applies when play has no override. Emit busy, finished and actionable error signals. Create the playback object only when needed. Run synthesis with asynchronous QProcess and WAV playback with QSoundEffect. |
| `controller.py` | One Qt `SessionController(store, speaker, rng)`. `start(config)`, `resume()`, `discard()`, `dispatch(action, expected_revision)`, `refill_word(draft, expected_revision)`, `play()`, `current_views()`, `can_undo` and judge-only `undo_target`. Emit `judgeChanged(JudgeView)`, `studentChanged(StudentView)`, `problem(message)` to judge only and `sessionClosed()` after closure. |
| `app.py`, `ui/` | Construct dependencies, acquire profile lock, own window lifetimes and route navigation. `HomeWindow.sessionReady(controller)` connects to one live coordinator, which attaches to current committed views and renders both top-level windows. Widgets request actions and display projections. |

Import inward toward pure records. Keep UI and SQL out of rules. Use standard Python types, parameterized SQL and explicit constructors. No general event bus. One process owns two independent top-level windows.

Use typed actions `Grade(correct)`, `SetHint(kind, visible)`, `Replace`, `Undo`, `Refill(word_id, level_id)`, `HideAll`, `End`, `Cancel` and `Finish`. The controller supplies session ID and revision metadata. Start at revision 1. The controller checks a hint against the current Word before dispatch. Refill requires a newly inserted ID from the controller's transaction. HideAll also applies on resume or display loss.

## Competition model

**Persisted session v1** lives in one SQLite row. The row owns ID, monotonically increasing revision, lifecycle and timestamps. Its JSON payload contains the following.

| Field | Meaning |
|---|---|
| `config` | Immutable ordered roster with integer IDs 1…N and ordered level IDs. Names are display labels. |
| `turn` | Zero-based round index, ordered starter IDs, cursor, ordered qualifier IDs, current word ID or null, eliminated player IDs with elimination round. |
| `pools` | Remaining word IDs by level in shuffled order, with the next draw at the end. Persist actual order, never rely on reproducing a seed. |
| `used` | IDs ever assigned in this session, including replacements and abandoned turns. Serialized as unique integers. |
| `decisions` | Ordered records of round, player ID, word ID and correct/incorrect. |
| `undo` | One pre-grade copy of turn fields and previous decision count. No nested snapshots, pool rewind or revision rewind. |
| `revealed`, `outcome` | Subset of definition/translation/example. Outcome is null or winner/shared/none/incomplete with ordered player IDs. |

Lifecycle is `playing`, `needs_words`, `results`, `closed` or `cancelled`. First three are recoverable. Display attachment, audio requests, button locks and keyboard focus are transient.

**Invariants** — Each competitor appears exactly once in eliminated, qualified or pending (the starter suffix from cursor). Remaining = qualified + pending. In play, current player is the first pending ID and current word is in used, at the configured level. Pools contain unique IDs disjoint from used. A restored turn can show its original word again. No ID is ever drawn twice. Never use a deleted row ID for a new word.

For A, B and C starting a round, if A passes and B misses, the cursor is 2. The judge sees 2 of 3 turns complete, one qualifier, one elimination and C pending. Both windows show 2 remaining. If C passes, the next starters are A and C in that order.

### Transitions

| Action | Guard and effect |
|---|---|
| Start | Validate roster, rounds and per-level counts again using the live store. Copy sorted ID lists, shuffle each with the injected RNG, set first starters to roster, cursor zero. Deal one word into used, hints empty. |
| SetHint(kind, visible) | Playing only. Set exactly that flag. Refuse unsafe content even if introduced outside administration. Never grade, redraw or trigger speech. |
| Replace | Playing only. For the current level reserve `pending_count − 1 + remaining_count × future_rounds_at_this_level` undrawn IDs. Require more than this reserve. Retain old ID in used, draw another for this player, clear reveals, leave decisions and undo intact. |
| Grade(correct) | Playing only. Save one undo frame, append the decision, move the current ID to qualifiers or eliminated, advance cursor, clear word and reveals. If pending remains, deal for the next player. Otherwise resolve the boundary below. |
| Boundary | Zero qualifiers → results with none. One → results with winner. More than one on last round → shared finalists. Otherwise increment round, take qualifiers as new starters, reset cursor and qualifiers, deal at the new level. Do this in the grading transaction. |
| Undo | From playing, needs_words or natural results with an undo frame. Restore its turn and truncate decisions. Keep current pools and used, clear frame, outcome and reveals. Resume playing with the original word. This reverses one grade even if a new word was already seen or replaced. |
| Empty pool on deal | Commit the valid grade and enter needs_words with pending player intact and no word. Offer Undo, Add word, End or Cancel. Use the existing editor restricted to a new unique word of the required level. Insert and allocate it in the same transaction, then resume. Never silently downgrade or reuse. |
| End / Cancel | Confirm separately with default Back. End from play or shortage stores incomplete standings at results, clears undo and awards no winner. Cancel closes as cancelled without a results screen. Stop audio, clear hints, keep the local record. |
| Finish | Acknowledge results → closed. Remove undo, close both windows and return home. No further actions on closed or cancelled sessions. |

If a replacement is refused, leave everything unchanged and explain the reserve. Shortage recovery is exceptional because setup budgets for the largest possible rounds. Undo deliberately retains already exposed draws. During an open session lock normal word edits, imports and deletion, including after a restart. Completed results use saved player labels and outcomes and never require old word rows to exist.

## Synchronization and recovery

1. Acquire `QLockFile` in the profile before opening its database. Reject a second live owner. Use process-aware stale lock handling after a crash. Leave normal exits clean.
2. Judge actions carry the revision **rendered when triggered**. Check active session identity, window attachment, busy flag, lifecycle and revision. Process one command at a time on the UI thread. Ignore duplicate requests. Keep audio independent.
3. Compute a candidate without mutating the committed object. Load its word and validate projections. Save the entire candidate in one short transaction with an expected-revision predicate. Increment exactly once. On conflict reload, on failure roll back and show a judge-only Retry message. Keep the prior committed view. Never advance just one window.
4. Stop obsolete playback on turn changes. Publish both immutable views from that committed candidate in the same event-loop turn. Replace all student labels together, including clearing hidden text. Never send a session, word object or judge view to the student widget. Ignore out-of-date callbacks.
5. Close or loss of the student screen blocks live controls, stops sound, clears reveals and offers Reopen on a verified screen. Screen loss must never move a visible judge answer onto the projector. Conceal private content during screen changes, require explicit confirmation before restoring it. For mirrored displays explain that Windows must be set to Extend or the projector disconnected. The OS can mirror private windows independently of the app.
6. On launch offer Resume or confirmed Discard for the one open session, including results. Validate payload version, roster partition, pool uniqueness, current and undo word references. Recheck display placement. Resume with a fresh revision, reveals empty, sound idle and no automatic grade. Render the saved word without drawing. Closing judge asks Save and exit, End, Cancel or Back. Save and exit leaves the session open.
7. If state is unreadable preserve the database, show its location and explain restore options. Never silently discard or seed over a damaged profile. Report short remedies without raw tracebacks. Keep diagnostics local, without names, words or CSV contents.

## Storage and interchange

Set a stable Qt application name `SpellingBee` and no organization prefix before calling [QStandardPaths.writableLocation(AppLocalDataLocation)](https://doc.qt.io/qt-6/qstandardpaths.html). Expect `%LOCALAPPDATA%\SpellingBee` or `~/.local/share/SpellingBee` with default XDG settings. Use `pathlib.Path`. Place `bee.sqlite3`, `audio/`, lock and backups there. Read bundled assets relative to the package, never the working directory. If the profile is unwritable, report the path and stop without falling back to the install tree.

| Table | Columns and constraints |
|---|---|
| `levels` | `id INTEGER PRIMARY KEY`, `name TEXT UNIQUE NOT NULL`, `sort_order INTEGER UNIQUE NOT NULL`. Initially Easy, Medium, Hard in that order. Query rows for every selector. |
| `words` | `id INTEGER PRIMARY KEY AUTOINCREMENT`, `english TEXT`, `normalized TEXT UNIQUE`, `level_id INTEGER REFERENCES levels(id) ON DELETE RESTRICT`, `definition_en TEXT`, `translation_ru TEXT`, `example_ru TEXT`, nullable `audio_key TEXT`. All except audio required and nonblank. Index level_id. |
| `settings` | `key TEXT PRIMARY KEY`, `value_json TEXT NOT NULL`. Typed defaults for voice, rate, preferred display and fullscreen. Unknown or unavailable choices fall back safely. |
| `sessions` | `id TEXT PRIMARY KEY` (UUID), `revision INTEGER`, `status TEXT`, `format_version INTEGER`, `payload_json TEXT`, `created_utc TEXT`, `updated_utc TEXT`. Required fields, status check and partial unique index on constant 1 for recoverable statuses. |

- Use `sqlite3` with foreign keys on, short busy timeout, default rollback journal and full synchronization. Explicit transaction per operation. Version schema via `PRAGMA user_version`. Back up existing databases with SQLite's backup API before migration. Reject unknown newer versions. Initialize schema, levels, starter words and version atomically only on first creation. Never reseed based on row count.
- Decode JSON into validated records, never pickle. Store level-to-ID maps with explicit integer conversion on read. Keep current and undo references valid while the catalog is locked. Use SQLite transactions for small updates. For large imports parse away from the GUI thread and batch writes on a worker-owned connection while competing edits and Start are disabled. Report errors via queued signals.
- Trim, normalize Unicode NFKC, map curly apostrophes to straight, collapse whitespace and casefold for keys. Preserve display casing. Accept one English word with internal hyphens or apostrophes, e.g. `mother-in-law`. Require Latin English letters, known difficulty, meaningful nonblank English definition and Cyrillic text in both Russian fields. Reject control characters. Require global uniqueness across all levels. Editing excludes its own ID. Apply the same normalization for search.
- Block the target in any hint after casefolding and normalization. Strip zero-width formatting and combining marks for detection. Reject exact tokens and spellings split into single letters by spaces, punctuation or hyphens. For answers of four or more letters also reject matches in compact letter sequences, including embedded answers. Reject mixed-script lookalike tokens for review. Check the concatenation of hints in display order for split spellings. Review sample content manually for semantic clues. At projection time suppress unsafe fields and warn only the judge.
- CSV header is exactly `english,difficulty,definition_en,translation_ru,example_ru`. UTF-8, accept optional BOM, export with BOM for Windows, comma delimiter, standard double quoting and newline handling. IDs and audio stay local. Reject unknown headers, malformed rows, invalid bytes, in-file duplicates and database collisions. Show line numbers, field names and remedies. Any validation error makes the report contain no importable drafts. Confirm one atomic database insert after preview or import nothing. Never overwrite on import. Export all words to a user-chosen path with overwrite confirmation. Replace the destination only after a successful write.

## Screens and interaction

Use Qt Widgets layouts, stretch, wrapping labels and scrolling lists. Use a system sans-serif with Cyrillic coverage (Segoe UI on Windows), dark navy text on light neutral surfaces, blue primary actions, green Correct, red Incorrect. Pair color with text and icons. Provide visible focus, tab order, accessible names and plain-text rendering. Aim for 11–13 pt body, ≥44 logical px action height and ≥56 px grading controls. Check 100–200% scaling. No essential action depends on hover.

| Screen | Layout and behavior |
|---|---|
| Home / recovery | Center title and four stacked actions. Recovery panel above actions shows last saved time and round with Resume and Discard. Prevent a second session. |
| Setup | Left column has count and scrollable editable roster, right has round count and one level selector per round. Generate Competitor 1, Competitor 2, etc. Keep surviving entries on resize. Require two or more unique trimmed names, positive round count and valid level per round. Show inline errors and per-level needed/available counts. Bottom row has student screen, fullscreen, Back and Start. Disable Start while invalid or submitting. |
| Administration | Search and level filter above a word/level table. Add, Edit, Delete, Import, Export. Editor has all fields, multiline hints, preview, optional WAV choose/remove, Save and Cancel. Confirm destructive changes. Show row errors beside fields or in the import report. |
| Settings | Voice selector with Auto and available English voices, Test, rate slider where supported, preferred display and fullscreen. Save or Cancel. Explain unavailable selections and fallback. |
| Judge | Header shows round/total, turn/total, remaining count and display status. Center shows competitor, large answer, difficulty, Pronounce/Replay and three full hints with independent Show/Hide controls. Side lists mark pending, qualified and eliminated. Bottom separates Correct and Incorrect from Replace and Undo. Place End and Cancel in a separate menu. Show a blocking recovery panel on shortage or lost display. |
| Student | Dark background, high-contrast light text. Header shows round and remaining count, large centered competitor label, then three fixed labeled hint regions. Initially blank bodies. Aim for 44–60 pt name, 28–40 pt hints at 1080p, wrap and scale with available space. Test longest content before projecting. Never truncate a clue silently. |
| Results | Show winner, shared finalists, no winner or incomplete as appropriate. Judge sees standings and elimination rounds, eligible Undo and Finish. Student sees only public result labels and safe names or numbers, no past words. |

**StudentView allowlist** — round number/total, safe competitor label, remaining count, three optional plain-text strings and optional public outcome. The controller pairs the payload with the committed revision. Use competitor number if a name would reveal the target. Use numbers for public results and keep full standings on the judge screen. Avoid fixed English labels that match the answer by using icons or numeric counters. Clear text even in hidden labels, tooltips, accessible descriptions, dialogs, title and status messages. No answer-bearing widget is ever constructed in this window. Use neutral titles and never display internal errors here.

**Screens** — enumerate `QGuiApplication.screens()`, show label and resolution. Default to a non-judge screen if available. On the selected screen set window handle screen and geometry before fullscreen. Revalidate saved selections by name and geometry. A single monitor defaults to side-by-side windowed rehearsal with a privacy warning. F11 toggles student fullscreen, Esc leaves fullscreen. Reopen creates a new student view from the committed revision.

**Judge shortcuts** — Space plays/replays, 1/2/3 toggle hints, Ctrl+Right grades correct, Ctrl+Left incorrect, Ctrl+R replaces, Ctrl+Z undoes. Limit to judge focus outside editors and dialogs. Disable auto-repeat. Stop double submissions with an immediate shared action lock, revision check and a post-transition delay of at least the system double-click interval before accepting another grade or replacement. Require key release. No default grading button. Confirm Undo with player and round, no answer on the projector. Disable undo when no frame exists.

## Audio and redistribution

**Playback order** — valid teacher WAV → selected English voice. Auto prefers bundled Piper, then an installed local English voice, then eSpeak NG. A failed Piper synthesis falls back to eSpeak NG. Use the same path for administration, settings previews and replay. An invalid override warns the judge and falls back. A missing output device prompts the judge to check speakers and retry. Never judge automatically.

- T11 evaluates Piper `en_US-ljspeech-high`, a CPU voice trained from scratch on the public-domain LJ Speech dataset. Its 22.05 kHz model is preferred over `en_US-lessac-medium` (research-restricted training data) and `en_US-amy-medium` (unclear recording rights). The model card describes a single American English speaker. The voice author's public-domain model matches the selected file by SHA-256; the exact source and attribution of the bundled engine dependencies remain release gates. Kokoro-82M is another Apache-2.0 candidate but needs a separate inference and phonemization stack. Human listening is necessary to determine spelling-contest quality.
- Bundle the checksum-pinned Piper runtime, model and configuration at build time. Invoke it as a child process with stdin, output a temporary WAV, use length scaling for speech speed, and play through the existing QSoundEffect path. Reuse the Qt process, queue the latest request until cancellation completes, and ignore stale callbacks without blocking the UI. Settings includes Piper alongside installed English voices; persist the selection using the existing `voice` field.

- Use [QTextToSpeech](https://doc.qt.io/qt-6/qtexttospeech.html) with [WinRT, then SAPI](https://doc.qt.io/qt-6/qttexttospeech-engines.html) where present. Enumerate locales and voices, explicitly choose English, prefer en-US and verify selection. Never select a mock or network engine. Only use installed voices through OS APIs. Redistribute no Microsoft voice files. Test offline because [installed voices vary](https://learn.microsoft.com/en-us/uwp/api/windows.media.speechsynthesis.speechsynthesizer.voice). Ubuntu can use the local fallback directly.
- Bundle the unmodified [eSpeak NG release](https://github.com/espeak-ng/espeak-ng/releases/tag/1.52.0) CLI, DLL and matching data as a private tool. Verify the [x64 MSI hash](https://github.com/microsoft/winget-pkgs/blob/master/manifests/e/eSpeak-NG/eSpeak-NG/1.52.0/eSpeak-NG.eSpeak-NG.installer.yaml) before administrative extraction in CI. Use the [upstream layout](https://github.com/espeak-ng/espeak-ng/blob/1.52.0/src/windows/installer/Product.wxs) without global installation, PATH or registry changes. Pass the data parent with `--path`, `-v en-us`, `--stdin` and `-w` to a unique temporary WAV via [CLI options](https://github.com/espeak-ng/espeak-ng/blob/1.52.0/src/espeak-ng.1.ronn). Use QProcess with argument list, no shell or blocking waits. Close stdin after the word. Play via QSoundEffect and clean up after completion or cancellation.
- Give each playback a generation number. Stop the preceding request and ignore late signals on replay, new assignment, undo or shutdown. Use Qt signals and a bounded timeout for errors. Try fallback once on synthesis failure. Keep grading responsive. Rate defaults to normal, map a modest slow/fast range to each supported backend. WAV overrides play at original speed.
- Validate short local PCM WAVs with the standard library, copy into the profile under generated filenames, store only a relative key. Reject invalid formats and traversal. Clear an old override when changing the spelling unless explicitly replaced. Keep the original user file untouched. No recording or microphone.
- eSpeak uses built-in rules and data, without a separately downloaded neural model. [Piper licensing](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md) distinguishes the current GPL-3.0-or-later engine from model rights. The selected archived native Piper release is MIT licensed but includes separately licensed dependencies; retain their notices and matching sources.

**Release obligations** — [eSpeak NG 1.52.0](https://github.com/espeak-ng/espeak-ng/blob/1.52.0/README.md#license-information) is GPL-3.0-or-later with additional notices including BSD. Ship its built-in [English data](https://github.com/espeak-ng/espeak-ng/blob/1.52.0/espeak-ng-data/lang/gmw/en-US) under the upstream distribution, without third-party voice packs. Retain notices, [license text and corresponding source](https://github.com/espeak-ng/espeak-ng/blob/1.52.0/COPYING), including build inputs and instructions. Keep CLI usage independent via plain text and WAV. Review the actual distribution and license compatibility before publication.

Use dynamically replaceable Qt libraries. Follow [Qt LGPL obligations](https://www.qt.io/development/open-source-lgpl-obligations) for PySide6, [TextToSpeech](https://doc.qt.io/qt-6/qttexttospeech-index.html) and [Multimedia](https://doc.qt.io/qt-6.10/qtmultimedia-index.html). Provide applicable license texts, attribution, matching library sources, replacement instructions and required user rights. Audit collected plugins, codecs, Python, runtime DLLs and [Inno Setup terms](https://jrsoftware.org/files/is/license.txt). Include notices with both packages and make corresponding sources available alongside each release. Block distribution on unresolved rights or missing source materials.

## Test vectors

Use an identity shuffle fixture with known draw order E1, E2, … and H1, H2, … for Easy and Hard. Also run seeded real shuffles to verify membership, reproducibility and uniqueness without brittle assertions about specific permutations.

| Input / actions | Expected behavior |
|---|---|
| One name, duplicate names, blank name, zero rounds or missing level | Reject before any draw or save. |
| A,B,C with Easy/Hard/Easy and 5 Easy | Need 6 Easy and 3 Hard. Identify shortfall even if the first round fits. |
| A fails, B fails, C passes | C still takes the third turn, then wins immediately at the boundary. If C fails instead, no winner. |
| A,B,C with Easy/Hard. A and C pass, B fails | Next round starts with A then C. Undo on H1 restores C on E3, B remains eliminated, H1 stays used. Regrade C correct → A receives H2. |
| Same three players, all pass Easy, exact supply of 3 Hard. Undo after H1 and regrade identically | H2 and H3 serve A and B. C waits for a fresh Hard word. Adding it resumes C, with no repeated assignment. |
| A,B on last round both pass | Shared result, Undo restores B's exact turn. Mark B incorrect → A wins. Finish closes undo. |
| A,B with 3 Easy for one round. Reveal two hints, replace E1 | E2 for A, all hints blank, no grade. Second replacement refused to reserve E3 for B. |
| Toggle all combinations, grade twice at same revision, replay then close student | One decision only, playback stopped, no further grading until reopened. Both views agree and hints stay hidden. |
| Target “apple”, hint “APPLE!” or “a-p-p-l-e”, competitor Apple | Reject unsafe hints. Project only competitor number. Inspect visible, hidden and accessible text. |
| Kill before and after grade commit, or inject disk failure | Recover exactly old or new revision, never a partial transition. No extra draw, duplicate grade or exposed hint. |
