"""SQLite catalog, settings, and recoverable competition snapshots."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping
from uuid import UUID, uuid4

from .models import (Config, Decision, Hint, Outcome, OutcomeKind, Player, Session,
                     Status, Turn, UndoFrame, Word)
from .models import Refill
from .rules import apply
from .words import WordDraft, normalize, validate_word

SCHEMA_VERSION = 1
SESSION_VERSION = 1
OPEN_STATUSES = ("playing", "needs_words", "results")
DEFAULT_LEVELS = ("Easy", "Medium", "Hard")
DEFAULT_SETTINGS = {"voice": "Auto", "rate": 0.0, "preferred_display": None, "fullscreen": False}


class StorageError(ValueError):
    pass


@dataclass(frozen=True)
class Level:
    id: int
    name: str
    sort_order: int


@dataclass(frozen=True)
class SavedSession:
    id: str
    revision: int
    session: Session
    updated_utc: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _word(row: sqlite3.Row) -> Word:
    return Word(row["id"], row["english"], row["level_id"], row["definition_en"],
                row["translation_ru"], row["example_ru"], row["audio_key"])


def _turn(raw: Mapping) -> Turn:
    return Turn(raw["round_index"], tuple(raw["starters"]), raw["cursor"], tuple(raw["qualified"]),
                tuple(tuple(item) for item in raw["eliminated"]), raw["word_id"])


def _decode(payload: str) -> Session:
    try:
        raw = json.loads(payload)
        config = Config(tuple(Player(**player) for player in raw["config"]["players"]),
                        tuple(raw["config"]["round_levels"]))
        turn = _turn(raw["turn"])
        undo = raw["undo"]
        outcome = raw["outcome"]
        session = Session(config, turn,
                          tuple((int(level), tuple(ids)) for level, ids in raw["pools"]),
                          tuple(raw["used"]),
                          tuple(Decision(**d) for d in raw["decisions"]),
                          UndoFrame(_turn(undo["turn"]), undo["decision_count"]) if undo else None,
                          frozenset(Hint(h) for h in raw["revealed"]),
                          Outcome(OutcomeKind(outcome["kind"]), tuple(outcome["player_ids"])) if outcome else None,
                          Status(raw["status"]))
        _validate_session(session)
        return session
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise StorageError("Saved competition state is invalid; keep the database for recovery") from exc


def _encode(session: Session) -> str:
    _validate_session(session)
    raw = asdict(session)
    raw["revealed"] = sorted(h.value for h in session.revealed)
    return json.dumps(raw, ensure_ascii=False, separators=(",", ":"))


def _validate_session(session: Session) -> None:
    c, t = session.config, session.turn
    player_ids = tuple(p.id for p in c.players)
    if len(player_ids) < 2 or player_ids != tuple(range(1, len(player_ids) + 1)) or not c.round_levels or any(not isinstance(i, int) or i <= 0 for i in c.round_levels):
        raise StorageError("Invalid roster")
    if not isinstance(t.round_index, int) or not isinstance(t.cursor, int) or not 0 <= t.round_index < len(c.round_levels) or not 0 <= t.cursor <= len(t.starters):
        raise StorageError("Invalid turn position")
    if len(t.starters) != len(set(t.starters)) or len(t.qualified) != len(set(t.qualified)) or len(t.eliminated) != len(set(p for p, _ in t.eliminated)):
        raise StorageError("Duplicate competitor in saved turn")
    groups = (set(t.qualified), {p for p, _ in t.eliminated}, set(t.starters[t.cursor:]))
    if any(groups[i] & groups[j] for i in range(3) for j in range(i + 1, 3)) or set.union(*groups) != set(player_ids):
        raise StorageError("Invalid competitor partition")
    pools = dict(session.pools)
    all_pool = [i for ids in pools.values() for i in ids]
    if len(pools) != len(session.pools) or len(all_pool) != len(set(all_pool)) or set(all_pool) & set(session.used):
        raise StorageError("Invalid word pools")
    if len(session.used) != len(set(session.used)) or not all(isinstance(i, int) and i > 0 for i in session.used + tuple(all_pool)):
        raise StorageError("Invalid consumed word IDs")
    if not set(c.round_levels).issubset(pools):
        raise StorageError("Word pool for a round is missing")
    if t.word_id is not None and t.word_id not in session.used:
        raise StorageError("Current word is missing")
    if session.status == Status.PLAYING and (t.word_id is None or t.cursor >= len(t.starters)):
        raise StorageError("Playing state has no word")
    if session.status == Status.NEEDS_WORDS and (t.word_id is not None or t.cursor >= len(t.starters)):
        raise StorageError("Word shortage state is invalid")
    if session.undo and (session.undo.turn.word_id not in session.used or session.undo.decision_count > len(session.decisions)):
        raise StorageError("Undo state is invalid")
    if any(d.player_id not in player_ids or d.word_id not in session.used or not isinstance(d.correct, bool) for d in session.decisions):
        raise StorageError("Judging history is invalid")
    if session.status == Status.RESULTS and session.outcome is None:
        raise StorageError("Results are missing")


class Store:
    def __init__(self, data_root: Path):
        self.data_root = Path(data_root)
        self.path = self.data_root / "bee.sqlite3"
        self.connection: sqlite3.Connection | None = None

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def _db(self) -> sqlite3.Connection:
        if self.connection is None:
            raise StorageError("Initialize the store first")
        return self.connection

    def initialize(self, seed: Iterable[WordDraft] = ()) -> None:
        if self.connection is not None:
            return
        self.data_root.mkdir(parents=True, exist_ok=True)
        existed = self.path.exists()
        db = sqlite3.connect(self.path, timeout=3)
        db.row_factory = sqlite3.Row
        db.create_function("normalize_text", 1, normalize, deterministic=True)
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 3000")
        db.execute("PRAGMA synchronous = FULL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            db.close()
            raise StorageError("Database was created by a newer application version")
        if version == 0 and existed:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if tables:
                db.close()
                raise StorageError("Unrecognized existing database; it was not changed")
            backup_path = self.path.with_suffix(".pre-v1.sqlite3")
            if not backup_path.exists():
                with sqlite3.connect(backup_path) as backup:
                    db.backup(backup)
        if version == 0:
            try:
                db.execute("BEGIN IMMEDIATE")
                schema = """
                    CREATE TABLE levels(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, sort_order INTEGER NOT NULL UNIQUE);
                    CREATE TABLE words(id INTEGER PRIMARY KEY AUTOINCREMENT, english TEXT NOT NULL, normalized TEXT NOT NULL UNIQUE,
                        level_id INTEGER NOT NULL REFERENCES levels(id) ON DELETE RESTRICT, definition_en TEXT NOT NULL,
                        translation_ru TEXT NOT NULL, example_ru TEXT NOT NULL, audio_key TEXT);
                    CREATE INDEX words_level ON words(level_id);
                    CREATE TABLE settings(key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
                    CREATE TABLE sessions(id TEXT PRIMARY KEY, revision INTEGER NOT NULL CHECK(revision >= 1),
                        status TEXT NOT NULL CHECK(status IN ('playing','needs_words','results','closed','cancelled')),
                        format_version INTEGER NOT NULL, payload_json TEXT NOT NULL, created_utc TEXT NOT NULL, updated_utc TEXT NOT NULL);
                    CREATE UNIQUE INDEX one_open_session ON sessions((1)) WHERE status IN ('playing','needs_words','results');
                """
                for statement in schema.split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.executemany("INSERT INTO levels(id,name,sort_order) VALUES(?,?,?)",
                               ((i, name, i) for i, name in enumerate(DEFAULT_LEVELS, 1)))
                self.connection = db
                for draft in seed:
                    self._insert(draft)
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                db.commit()
            except Exception:
                db.rollback()
                db.close()
                self.connection = None
                raise
        else:
            self.connection = db

    def list_levels(self) -> tuple[Level, ...]:
        return tuple(Level(*r) for r in self._db().execute("SELECT id,name,sort_order FROM levels ORDER BY sort_order"))

    def level_names(self) -> dict[str, int]:
        return {level.name.casefold(): level.id for level in self.list_levels()}

    def list_words(self, query: str = "", level_id: int | None = None) -> tuple[Word, ...]:
        sql = "SELECT * FROM words WHERE 1=1"
        args: list[object] = []
        if query.strip():
            sql += " AND (instr(normalized, ?) > 0 OR instr(normalize_text(definition_en), ?) > 0 OR instr(normalize_text(translation_ru), ?) > 0 OR instr(normalize_text(example_ru), ?) > 0)"
            args.extend((normalize(query),) * 4)
        if level_id is not None:
            sql += " AND level_id = ?"
            args.append(level_id)
        return tuple(_word(r) for r in self._db().execute(sql + " ORDER BY normalized,id", args))

    def get_word(self, word_id: int) -> Word | None:
        row = self._db().execute("SELECT * FROM words WHERE id=?", (word_id,)).fetchone()
        return _word(row) if row else None

    def ids_by_level(self) -> dict[int, tuple[int, ...]]:
        return {level.id: tuple(r[0] for r in self._db().execute("SELECT id FROM words WHERE level_id=? ORDER BY id", (level.id,)))
                for level in self.list_levels()}

    def _assert_catalog_unlocked(self) -> None:
        if self.load_open() is not None:
            raise StorageError("Finish or cancel the open competition before changing words")

    def _insert(self, draft: WordDraft) -> int:
        checked = validate_word(asdict(draft), {level.id for level in self.list_levels()})
        cursor = self._db().execute("""INSERT INTO words(english,normalized,level_id,definition_en,translation_ru,example_ru,audio_key)
                    VALUES(?,?,?,?,?,?,?)""", (checked.english, normalize(checked.english), checked.level_id,
                                                  checked.definition_en, checked.translation_ru, checked.example_ru, checked.audio_key))
        return cursor.lastrowid

    def save_word(self, fields: Mapping[str, object] | WordDraft, word_id: int | None = None) -> Word:
        db = self._db()
        checked = validate_word(asdict(fields) if isinstance(fields, WordDraft) else fields, {level.id for level in self.list_levels()})
        audio_supplied = isinstance(fields, WordDraft) or "audio_key" in fields
        try:
            with db:
                self._assert_catalog_unlocked()
                if word_id is None:
                    identifier = self._insert(checked)
                else:
                    previous = self.get_word(word_id)
                    if previous is None:
                        raise StorageError("Word no longer exists")
                    same_spelling = normalize(previous.english) == normalize(checked.english)
                    audio_key = checked.audio_key if same_spelling and audio_supplied else previous.audio_key if same_spelling else None
                    db.execute("""UPDATE words SET english=?,normalized=?,level_id=?,definition_en=?,translation_ru=?,example_ru=?,audio_key=? WHERE id=?""",
                               (checked.english, normalize(checked.english), checked.level_id, checked.definition_en,
                                checked.translation_ru, checked.example_ru, audio_key, word_id))
                    identifier = word_id
            result = self.get_word(identifier)
            assert result is not None
            return result
        except sqlite3.IntegrityError as exc:
            raise StorageError("Duplicate word or invalid difficulty") from exc

    def delete_word(self, word_id: int) -> None:
        with self._db():
            self._assert_catalog_unlocked()
            if self._db().execute("DELETE FROM words WHERE id=?", (word_id,)).rowcount != 1:
                raise StorageError("Word no longer exists")

    def insert_batch(self, drafts: Iterable[WordDraft]) -> tuple[Word, ...]:
        identifiers = []
        try:
            with self._db():
                self._assert_catalog_unlocked()
                for draft in drafts:
                    identifiers.append(self._insert(draft))
        except sqlite3.IntegrityError as exc:
            raise StorageError("Duplicate word or invalid difficulty; no words imported") from exc
        words = tuple(self.get_word(i) for i in identifiers)
        if any(word is None for word in words):
            raise StorageError("Imported word could not be read back")
        return words

    def load_settings(self) -> dict[str, object]:
        result = DEFAULT_SETTINGS.copy()
        for row in self._db().execute("SELECT key,value_json FROM settings"):
            try:
                value = json.loads(row["value_json"])
            except (ValueError, TypeError):
                continue
            key = row["key"]
            if key == "voice" and isinstance(value, str):
                result[key] = value
            elif key == "rate" and isinstance(value, (int, float)) and not isinstance(value, bool) and -1 <= value <= 1:
                result[key] = value
            elif key == "preferred_display" and (value is None or isinstance(value, str)):
                result[key] = value
            elif key == "fullscreen" and isinstance(value, bool):
                result[key] = value
        return result

    def save_settings(self, changes: Mapping[str, object]) -> None:
        allowed = DEFAULT_SETTINGS
        if any(k not in allowed for k in changes):
            raise StorageError("Unknown setting")
        candidate = self.load_settings() | dict(changes)
        if (not isinstance(candidate["voice"], str) or not candidate["voice"].strip() or
            not isinstance(candidate["rate"], (int, float)) or isinstance(candidate["rate"], bool) or not -1 <= candidate["rate"] <= 1 or
            candidate["preferred_display"] is not None and (not isinstance(candidate["preferred_display"], str) or not candidate["preferred_display"].strip()) or
            not isinstance(candidate["fullscreen"], bool)):
            raise StorageError("Invalid setting value")
        with self._db():
            self._db().executemany("INSERT INTO settings(key,value_json) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
                                   ((k, json.dumps(v, ensure_ascii=False)) for k, v in changes.items()))

    def load_open(self) -> SavedSession | None:
        row = self._db().execute("SELECT * FROM sessions WHERE status IN ('playing','needs_words','results')").fetchone()
        if row is None:
            return None
        if row["format_version"] != SESSION_VERSION:
            raise StorageError("Unknown competition format version")
        session = _decode(row["payload_json"])
        if session.status.value != row["status"]:
            raise StorageError("Competition status does not match saved payload")
        self._check_word_references(session)
        return SavedSession(row["id"], row["revision"], session, row["updated_utc"])

    def discard_session(self, expected_revision: int, session_id: str) -> SavedSession:
        """Mark the current recoverable session cancelled without awarding results."""
        current = self.load_open()
        if current is None or current.id != session_id or current.revision != expected_revision:
            raise StorageError("Competition changed elsewhere; reload before retrying")
        candidate = replace(current.session, status=Status.CANCELLED, undo=None,
                            revealed=frozenset(), outcome=None)
        return self.save_session(candidate, expected_revision, session_id)

    def _check_word_references(self, session: Session) -> None:
        for word_id, level_id in ((session.turn.word_id, session.config.round_levels[session.turn.round_index]),
                                  (session.undo.turn.word_id, session.config.round_levels[session.undo.turn.round_index]) if session.undo else (None, None)):
            if word_id is not None:
                word = self.get_word(word_id)
                if word is None or word.level_id != level_id:
                    raise StorageError("A saved competition word is missing or has changed difficulty")

    def save_session(self, candidate: Session, expected_revision: int | None, session_id: str | None = None) -> SavedSession:
        """Commit a complete state with optimistic revision checking.

        None starts a new UUID session. Subsequent saves require its ID and prior revision.
        """
        db = self._db()
        payload = _encode(candidate)
        self._check_word_references(candidate)
        now = _utc_now()
        if expected_revision is None:
            if session_id is not None:
                raise StorageError("New session ID is generated by storage")
            session_id = str(uuid4())
            try:
                with db:
                    db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)",
                               (session_id, 1, candidate.status.value, SESSION_VERSION, payload, now, now))
            except sqlite3.IntegrityError as exc:
                raise StorageError("An open competition already exists") from exc
            return SavedSession(session_id, 1, candidate, now)
        try:
            UUID(str(session_id))
        except (TypeError, ValueError) as exc:
            raise StorageError("Existing session ID is required") from exc
        with db:
            cursor = db.execute("""UPDATE sessions SET revision=revision+1,status=?,payload_json=?,updated_utc=?
                    WHERE id=? AND revision=?""", (candidate.status.value, payload, now, session_id, expected_revision))
            if cursor.rowcount != 1:
                raise StorageError("Competition changed elsewhere; reload before retrying")
        return SavedSession(session_id, expected_revision + 1, candidate, now)

    def refill_session(self, draft: WordDraft, expected_revision: int, session_id: str) -> SavedSession:
        """Insert a shortage word and advance its session in one transaction."""
        db = self._db()
        db.execute("BEGIN IMMEDIATE")
        try:
            current = self.load_open()
            if current is None or current.id != session_id or current.revision != expected_revision:
                raise StorageError("Competition changed elsewhere; reload before retrying")
            word_id = self._insert(draft)
            candidate = apply(current.session, Refill(word_id, draft.level_id))
            payload = _encode(candidate)
            updated_utc = _utc_now()
            db.execute("UPDATE sessions SET revision=revision+1,status=?,payload_json=?,updated_utc=? WHERE id=?",
                       (candidate.status.value, payload, updated_utc, session_id))
            db.commit()
        except Exception:
            db.rollback()
            raise
        return SavedSession(session_id, expected_revision + 1, candidate, updated_utc)
