"""Commit-first coordination between pure rules, local storage, and views."""

from __future__ import annotations

import random
import sqlite3
from dataclasses import replace

from PySide6.QtCore import QObject, Signal

from .audio import Speaker, resolve_override
from .models import (Cancel, Config, End, Finish, Grade, HideAll, Hint, Refill,
                     Replace, Session, SetHint, Status, Undo)
from .rules import RuleError, Shuffler, apply, start
from .storage import SavedSession, StorageError, Store
from .views import JudgeView, StudentView, judge_view, student_view
from .words import WordDraft, safe_hint


class SessionController(QObject):
    """Own one authoritative session and publish safe projections after commits."""

    judgeChanged = Signal(object)
    studentChanged = Signal(object)
    problem = Signal(str)
    sessionClosed = Signal()

    def __init__(self, store: Store, speaker: Speaker, rng: Shuffler | None = None,
                 parent: QObject | None = None):
        super().__init__(parent)
        self.store = store
        self.speaker = speaker
        self.rng = rng or random.Random()
        self._session: Session | None = None
        self._session_id: str | None = None
        self._revision: int | None = None
        self._dispatching = False
        self.speaker.error.connect(self._speaker_error)

    @property
    def revision(self) -> int | None:
        return self._revision

    @property
    def session_id(self) -> str | None:
        return self._session_id

    @property
    def status(self) -> Status | None:
        return self._session.status if self._session is not None else None

    @property
    def can_undo(self) -> bool:
        return self._session is not None and self._session.undo is not None and self._session.status in (
            Status.PLAYING, Status.NEEDS_WORDS, Status.RESULTS)

    @property
    def undo_target(self) -> tuple[str, int] | None:
        if not self.can_undo or self._session is None or self._session.undo is None:
            return None
        turn = self._session.undo.turn
        player_id = turn.starters[turn.cursor]
        player = next(player for player in self._session.config.players if player.id == player_id)
        return player.name, turn.round_index + 1

    def current_views(self) -> tuple[JudgeView, StudentView] | None:
        """Return projections for attaching a new live window to committed state."""
        if self._session is None:
            return None
        return self._views(self._session)

    def _speaker_error(self, message: str) -> None:
        self.problem.emit(message)

    def _reject(self, message: str) -> bool:
        self.problem.emit(message)
        return False

    def _begin_command(self) -> bool:
        if self._dispatching:
            return self._reject("Another competition action is still being saved")
        self._dispatching = True
        return True

    def _finish_command(self) -> None:
        self._dispatching = False

    def _views(self, session: Session) -> tuple[JudgeView, StudentView]:
        word = self.store.get_word(session.turn.word_id) if session.status == Status.PLAYING else None
        return judge_view(session, word), student_view(session, word)

    def _publish(self, session: Session) -> None:
        judge, student = self._views(session)
        self.judgeChanged.emit(judge)
        self.studentChanged.emit(student)

    def _adopt(self, saved: SavedSession, *, stop_audio: bool) -> None:
        if stop_audio:
            self.speaker.stop()
        self._session = saved.session
        self._session_id = saved.id
        self._revision = saved.revision
        self._publish(saved.session)

    def start(self, config: Config) -> bool:
        if not self._begin_command():
            return False
        try:
            if self._session is not None:
                return self._reject("A competition is already active")
            if self.store.load_open() is not None:
                return self._reject("An open competition already exists; resume or discard it first")
            candidate = start(config, self.store.ids_by_level(), self.rng)
            saved = self.store.save_session(candidate, None)
            self._adopt(saved, stop_audio=True)
            return True
        except (RuleError, StorageError, sqlite3.Error, ValueError) as exc:
            return self._reject(str(exc))
        finally:
            self._finish_command()

    def resume(self) -> bool:
        if not self._begin_command():
            return False
        try:
            if self._session is not None:
                return self._reject("A competition is already active")
            saved = self.store.load_open()
            if saved is None:
                return self._reject("There is no saved competition to resume")
            candidate = replace(saved.session, revealed=frozenset())
            clean = self.store.save_session(candidate, saved.revision, saved.id)
            self._adopt(clean, stop_audio=True)
            return True
        except (StorageError, sqlite3.Error, ValueError) as exc:
            return self._reject(str(exc))
        finally:
            self._finish_command()

    def _reload_after_conflict(self) -> None:
        try:
            saved = self.store.load_open()
        except (StorageError, sqlite3.Error, ValueError) as exc:
            self.problem.emit(f"Competition state could not be reloaded: {exc}")
            return
        self.speaker.stop()
        if saved is None:
            self._session = None
            self._session_id = None
            self._revision = None
            self.sessionClosed.emit()
            return
        self._adopt(saved, stop_audio=False)

    def _safe_hint(self, session: Session, kind: Hint) -> bool:
        if not isinstance(kind, Hint):
            return False
        word_id = session.turn.word_id
        word = self.store.get_word(word_id) if word_id is not None else None
        if word is None:
            return False
        attribute = {
            Hint.DEFINITION: "definition_en",
            Hint.TRANSLATION: "translation_ru",
            Hint.EXAMPLE: "example_ru",
        }[kind]
        value = getattr(word, attribute)
        all_hints = " ".join((word.definition_en, word.translation_ru, word.example_ru))
        return safe_hint(word.english, value) and safe_hint(word.english, all_hints)

    def dispatch(self, action: object, expected_revision: int) -> bool:
        if not self._begin_command():
            return False
        try:
            if self._session is None or self._session_id is None or self._revision is None:
                return self._reject("There is no active competition")
            if expected_revision != self._revision:
                return self._reject("This control is out of date; use the latest competition view")
            if isinstance(action, Refill):
                return self._reject("Add a new word with refill_word so insertion and resume are saved together")
            if isinstance(action, SetHint) and action.visible and not self._safe_hint(self._session, action.kind):
                return self._reject("This hint may reveal the answer and cannot be shown to students")
            candidate = apply(self._session, action)
            if candidate == self._session:
                return False
            saved = self.store.save_session(candidate, self._revision, self._session_id)
            stop_audio = (candidate.status != Status.PLAYING or
                          candidate.turn.word_id != self._session.turn.word_id)
            self._adopt(saved, stop_audio=stop_audio)
            if candidate.status in (Status.CLOSED, Status.CANCELLED):
                self._session = None
                self._session_id = None
                self._revision = None
                self.sessionClosed.emit()
            return True
        except (RuleError, StorageError, sqlite3.Error, ValueError) as exc:
            if isinstance(exc, StorageError) and "changed elsewhere" in str(exc):
                self._reload_after_conflict()
            return self._reject(str(exc))
        finally:
            self._finish_command()

    def refill_word(self, draft: WordDraft, expected_revision: int) -> bool:
        if not self._begin_command():
            return False
        try:
            if self._session is None or self._session_id is None or self._revision is None:
                return self._reject("There is no active competition")
            if expected_revision != self._revision:
                return self._reject("This control is out of date; use the latest competition view")
            saved = self.store.refill_session(draft, self._revision, self._session_id)
            self._adopt(saved, stop_audio=True)
            return True
        except (RuleError, StorageError, sqlite3.Error, ValueError) as exc:
            if isinstance(exc, StorageError) and "changed elsewhere" in str(exc):
                self._reload_after_conflict()
            return self._reject(str(exc))
        finally:
            self._finish_command()

    def discard(self) -> bool:
        if not self._begin_command():
            return False
        try:
            if self._session_id is None or self._revision is None:
                saved = self.store.load_open()
                if saved is None:
                    return self._reject("There is no saved competition to discard")
                session_id, revision = saved.id, saved.revision
            else:
                session_id, revision = self._session_id, self._revision
            self.store.discard_session(revision, session_id)
            self.speaker.stop()
            self._session = None
            self._session_id = None
            self._revision = None
            self.sessionClosed.emit()
            return True
        except (StorageError, sqlite3.Error, ValueError) as exc:
            if isinstance(exc, StorageError) and "changed elsewhere" in str(exc):
                self._reload_after_conflict()
            return self._reject(str(exc))
        finally:
            self._finish_command()

    def play(self) -> bool:
        session = self._session
        if session is None or session.status != Status.PLAYING or session.turn.word_id is None:
            return self._reject("There is no word to pronounce")
        try:
            word = self.store.get_word(session.turn.word_id)
        except (StorageError, sqlite3.Error) as exc:
            return self._reject(f"The current word could not be loaded: {exc}")
        if word is None:
            return self._reject("The current word is missing from the catalog")
        wav_path = None
        if word.audio_key:
            try:
                wav_path = resolve_override(self.store.data_root, word.audio_key)
            except ValueError as exc:
                self.problem.emit(f"The saved WAV could not be used; trying the English voice instead: {exc}")
        self.speaker.play(word.english, wav_path)
        return True
