"""Commit-first session coordination, conflict handling, and recovery."""

from __future__ import annotations

from dataclasses import fields

from PySide6.QtCore import QObject, Signal

from spelling_bee.app import acquire_profile_lock
from spelling_bee.controller import SessionController
from spelling_bee.models import (Config, Finish, Grade, Hint, OutcomeKind, Player,
                                 SetHint, Status, Undo, End, Cancel)
from spelling_bee.rules import apply
from spelling_bee.storage import StorageError, Store
from spelling_bee.words import WordDraft


class ReverseShuffle:
    def shuffle(self, values: list[int]) -> None:
        values.reverse()


class FakeSpeaker(QObject):
    error = Signal(str)

    def __init__(self):
        super().__init__()
        self.stops = 0
        self.plays: list[tuple[str, object, float]] = []

    def stop(self) -> None:
        self.stops += 1

    def play(self, text: str, wav_path=None, rate: float = 0.0) -> None:
        self.plays.append((text, wav_path, rate))


def draft(english: str) -> WordDraft:
    return WordDraft(english, 1, "A clue about a fruit", "фрукт", "Она положила фрукт в корзину.")


def config(players: int = 2, rounds: tuple[int, ...] = (1,)) -> Config:
    return Config(tuple(Player(i, f"Player {i}") for i in range(1, players + 1)), rounds)


def seeded_store(root, count: int = 8) -> Store:
    store = Store(root)
    store.initialize(tuple(draft(name) for name in
                          ("apple", "banana", "cherry", "grape", "lemon", "peach", "plum", "mango")[:count]))
    return store


def make_controller(store: Store, speaker: FakeSpeaker) -> SessionController:
    return SessionController(store, speaker, ReverseShuffle())


def test_start_commits_before_publishing_safe_views_and_play_uses_current_word(qtbot, tmp_path):
    store = seeded_store(tmp_path, 2)
    speaker = FakeSpeaker()
    controller = make_controller(store, speaker)
    judges = []
    students = []

    def observe_judge(view):
        saved = store.load_open()
        assert saved is not None and saved.revision == controller.revision
        judges.append(view)

    controller.judgeChanged.connect(observe_judge)
    controller.studentChanged.connect(students.append)
    assert controller.start(config())
    assert controller.revision == 1
    assert judges[-1].word.id == store.load_open().session.turn.word_id
    assert students[-1].competitor_label == "Player 1"
    assert "word" not in {field.name for field in fields(students[-1])}
    assert controller.play()
    assert speaker.plays[-1][0] == judges[-1].word.english
    assert speaker.stops == 1
    store.close()


def test_hint_revision_rejects_duplicates_and_unsafe_content(qtbot, tmp_path):
    store = seeded_store(tmp_path, 2)
    speaker = FakeSpeaker()
    controller = make_controller(store, speaker)
    problems = []
    controller.problem.connect(problems.append)
    assert controller.start(config())
    first_revision = controller.revision
    assert controller.dispatch(SetHint(Hint.DEFINITION, True), first_revision)
    assert controller.revision == first_revision + 1
    assert not controller.dispatch(SetHint(Hint.TRANSLATION, True), first_revision)
    assert not controller.dispatch(SetHint(Hint.DEFINITION, True), controller.revision)
    assert controller.revision == first_revision + 1

    current = store.load_open()
    with store.connection:
        store.connection.execute("UPDATE words SET definition_en='apple fruit clue' WHERE id=?",
                                 (current.session.turn.word_id,))
    assert not controller.dispatch(SetHint(Hint.DEFINITION, True), controller.revision)
    assert store.load_open().session.revealed == frozenset({Hint.DEFINITION})
    assert any("reveal the answer" in message for message in problems)
    store.close()


def test_failed_save_does_not_advance_or_publish(qtbot, tmp_path, monkeypatch):
    store = seeded_store(tmp_path, 2)
    speaker = FakeSpeaker()
    controller = make_controller(store, speaker)
    published = []
    problems = []
    controller.judgeChanged.connect(published.append)
    controller.problem.connect(problems.append)
    assert controller.start(config())
    before = store.load_open()
    revision = controller.revision
    publish_count = len(published)

    def fail_save(*_args, **_kwargs):
        raise StorageError("disk write failed")

    monkeypatch.setattr(store, "save_session", fail_save)
    assert not controller.dispatch(Grade(True), revision)
    assert controller.revision == revision
    assert store.load_open() == before
    assert len(published) == publish_count
    assert problems[-1] == "disk write failed"
    store.close()


def test_external_revision_conflict_reloads_committed_snapshot(tmp_path):
    root = tmp_path / "profile"
    store = seeded_store(root, 2)
    speaker = FakeSpeaker()
    controller = make_controller(store, speaker)
    assert controller.start(config())
    external = Store(root)
    external.initialize()
    saved = external.load_open()
    updated = apply(saved.session, SetHint(Hint.TRANSLATION, True))
    external.save_session(updated, saved.revision, saved.id)

    assert not controller.dispatch(Grade(True), saved.revision)
    assert controller.revision == saved.revision + 1
    assert controller.status == Status.PLAYING
    assert external.load_open().session.revealed == frozenset({Hint.TRANSLATION})
    assert controller.dispatch(Grade(True), controller.revision)
    external.close()
    store.close()


def test_resume_clears_reveals_and_restores_interrupted_results_undo(qtbot, tmp_path):
    store = seeded_store(tmp_path, 3)
    speaker = FakeSpeaker()
    first = make_controller(store, speaker)
    assert first.start(config())
    original_word_id = store.load_open().session.turn.word_id
    assert first.dispatch(SetHint(Hint.DEFINITION, True), first.revision)
    revision_before_resume = first.revision
    store.close()

    reopened = Store(tmp_path)
    reopened.initialize()
    second_speaker = FakeSpeaker()
    second = make_controller(reopened, second_speaker)
    assert second.resume()
    assert second.revision == revision_before_resume + 1
    assert reopened.load_open().session.revealed == frozenset()
    assert reopened.load_open().session.turn.word_id == original_word_id
    assert second_speaker.stops == 1

    assert second.dispatch(Grade(True), second.revision)
    assert second.dispatch(Grade(True), second.revision)
    assert second.status == Status.RESULTS
    result_word_id = reopened.load_open().session.undo.turn.word_id
    reopened.close()

    recovered = Store(tmp_path)
    recovered.initialize()
    third = make_controller(recovered, FakeSpeaker())
    assert third.resume()
    assert third.status == Status.RESULTS
    assert third.dispatch(Undo(), third.revision)
    saved = recovered.load_open()
    assert saved.session.status == Status.PLAYING
    assert saved.session.turn.word_id == result_word_id
    recovered.close()


def test_refill_is_atomic_and_discard_closes_recoverable_results(qtbot, tmp_path):
    store = seeded_store(tmp_path, 6)
    speaker = FakeSpeaker()
    controller = make_controller(store, speaker)
    assert controller.start(config(3, (1, 1)))

    for _ in range(3):
        assert controller.dispatch(Grade(True), controller.revision)
    assert controller.dispatch(Undo(), controller.revision)
    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.status == Status.NEEDS_WORDS
    previous = store.load_open()
    assert not controller.refill_word(draft("apple"), controller.revision)
    assert store.load_open() == previous
    assert controller.refill_word(draft("mystery"), controller.revision)
    assert controller.status == Status.PLAYING
    assert store.get_word(store.load_open().session.turn.word_id).english == "mystery"

    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.status == Status.RESULTS
    with qtbot.waitSignal(controller.sessionClosed, timeout=1000):
        assert controller.discard()
    assert store.load_open() is None
    assert controller.revision is None
    store.close()


def test_finish_allows_new_session_and_second_controller_cannot_start_again(tmp_path):
    store = seeded_store(tmp_path, 4)
    first = make_controller(store, FakeSpeaker())
    second = make_controller(store, FakeSpeaker())
    assert first.start(config())
    assert not second.start(config())
    assert first.dispatch(Grade(False), first.revision)
    assert first.dispatch(Grade(False), first.revision)
    assert first.status == Status.RESULTS
    assert first.dispatch(Finish(), first.revision)
    assert first.status is None
    assert store.load_open() is None
    assert first.start(config())
    store.close()


def test_end_creates_incomplete_results_and_cancel_closes_without_awarding(qtbot, tmp_path):
    store = seeded_store(tmp_path, 4)
    controller = make_controller(store, FakeSpeaker())
    assert controller.start(config())
    assert controller.dispatch(End(), controller.revision)
    saved = store.load_open()
    assert saved.session.status == Status.RESULTS
    assert saved.session.outcome.kind == OutcomeKind.INCOMPLETE
    assert controller.dispatch(Finish(), controller.revision)

    assert controller.start(config())
    with qtbot.waitSignal(controller.sessionClosed, timeout=1000):
        assert controller.dispatch(Cancel(), controller.revision)
    assert controller.status is None
    assert store.load_open() is None
    store.close()


def test_profile_lock_rejects_a_second_process(tmp_path):
    first = acquire_profile_lock(tmp_path)
    try:
        try:
            acquire_profile_lock(tmp_path)
        except RuntimeError as exc:
            assert "already open" in str(exc)
        else:
            raise AssertionError("a second process acquired the live profile lock")
    finally:
        first.unlock()
    second = acquire_profile_lock(tmp_path)
    second.unlock()
