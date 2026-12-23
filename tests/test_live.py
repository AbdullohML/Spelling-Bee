"""Qt integration tests for the judge, student, and results windows."""

from __future__ import annotations

from dataclasses import replace
from itertools import product
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Signal, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QMessageBox
from PySide6.QtTest import QTest

from spelling_bee.controller import SessionController
from spelling_bee.models import Config, Grade, Hint, Player, SetHint, Status, Undo, Word
from spelling_bee.storage import Store
from spelling_bee.ui.home import HomeWindow
from spelling_bee.ui.live import CloseChoice, LiveCoordinator
from spelling_bee.words import WordDraft


class FakeSpeaker(QObject):
    error = Signal(str)

    def __init__(self):
        super().__init__()
        self.stops = 0

    def stop(self):
        self.stops += 1

    def play(self, *_args, **_kwargs):
        pass


class ReverseShuffle:
    def shuffle(self, values):
        values.reverse()


def build_store(root: Path, per_level: int = 6) -> Store:
    store = Store(root)
    drafts = []
    words = ("apple", "planet", "window", "garden", "candle", "silver")
    for level_id in (1, 2, 3):
        for index in range(per_level):
            word = words[index % len(words)] + ("a", "e", "i")[level_id - 1] + ("" if index < len(words) else "b")
            drafts.append(WordDraft(word, level_id, "A useful English description",
                                    "перевод слова", "Ученики обсудили перевод слова."))
    store.initialize(tuple(drafts))
    return store


def create_live(qtbot, store, config: Config):
    speaker = FakeSpeaker()
    controller = SessionController(store, speaker, ReverseShuffle())
    assert controller.start(config)
    home = HomeWindow(store, controller, speaker, store.data_root, screens=())
    qtbot.addWidget(home)
    home.show()
    live = LiveCoordinator(home, store, speaker, store.data_root, screens=())
    home.sessionReady.connect(live.open)
    home._session_ready(controller)
    qtbot.waitUntil(lambda: live.judge is not None and live.student is not None)
    return speaker, controller, home, live


def test_live_windows_keep_answer_private_and_render_all_hint_combinations(qtbot, tmp_path):
    store = build_store(tmp_path)
    _, controller, _home, live = create_live(
        qtbot, store, Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    judge, student = live.judge, live.student
    assert judge is not None and student is not None
    answer = judge.answer.text()
    assert answer
    assert not hasattr(student, "answer")
    assert answer not in " ".join(label.text() for label in [student.competitor, *student.clues, student.outcome])
    assert [label.accessibleName() for label in student.clues] == ["Clue 1", "Clue 2", "Clue 3"]

    kinds = tuple(Hint)
    previous = (False, False, False)
    for bits in product((False, True), repeat=3):
        for kind, visible in zip(kinds, bits):
            if visible != previous[list(kinds).index(kind)]:
                revision = controller.revision
                assert revision is not None
                assert controller.dispatch(SetHint(kind, visible), revision)
        expected = [label.text() for label in judge.hint_texts]
        public = [label.text() for label in student.clues]
        assert [bool(text) for text in public] == list(bits)
        assert all(answer not in text for text in public)
        assert [bool(text) for text in expected] == list(bits)
        for bit, label in zip(bits, student.clues):
            if not bit:
                assert label.text() == label.toolTip() == label.accessibleDescription() == ""
        previous = bits

    assert student.header.text().startswith("Round 1 of 1")
    assert judge.pendingList.text() == "Asha\nMila"
    store.close()


def test_double_grade_is_locked_and_student_close_hides_clues_until_reopened(qtbot, tmp_path):
    store = build_store(tmp_path)
    speaker, controller, _home, live = create_live(
        qtbot, store, Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    judge, student = live.judge, live.student
    assert judge is not None and student is not None
    assert controller.dispatch(SetHint(Hint.TRANSLATION, True), controller.revision)
    assert student.clues[1].text() == "перевод слова"
    before = controller.revision
    judge._request(Grade(True), require_attached=True)
    judge._request(Grade(False), require_attached=True)
    saved = store.load_open()
    assert saved is not None and len(saved.session.decisions) == 1 and saved.revision == before + 1
    assert student.clues[1].text() == ""
    qtbot.waitUntil(judge.correct_button.isEnabled, timeout=1500)

    student.close()
    assert live.student is None
    assert controller.current_views()[1].translation_ru is None
    assert speaker.stops > 0
    assert not judge.correct_button.isEnabled()
    assert judge.reopen_button.isVisible()
    judge.reopen_button.click()
    assert live.student is not None
    assert live.student.clues[1].text() == ""
    assert judge.correct_button.isEnabled()
    store.close()


def test_shared_results_undo_restores_last_turn_then_finish_returns_home(qtbot, tmp_path, monkeypatch):
    store = build_store(tmp_path)
    _speaker, controller, home, live = create_live(
        qtbot, store, Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.status == Status.RESULTS
    assert live.results is not None and live.student is not None
    assert live.results.summary.text() == "Shared result: Asha, Mila"
    assert live.student.outcome.text() == "Shared result: Competitor 1, Competitor 2"
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    live.results.undo_button.click()
    assert controller.status == Status.PLAYING
    assert live.judge is not None and live.judge.isVisible()
    assert live.judge.competitor.text() == "Mila"
    assert controller.can_undo is False
    assert controller.dispatch(Grade(False), controller.revision)
    assert controller.status == Status.RESULTS
    assert live.results is not None
    assert "Winner: Asha" == live.results.summary.text()
    live.results.finish_button.click()
    assert controller.status is None
    assert home.isVisible()
    assert store.load_open() is None
    store.close()


def test_save_exit_and_reopen_renders_same_committed_word_without_drawing(qtbot, tmp_path, monkeypatch):
    store = build_store(tmp_path)
    _speaker, controller, home, live = create_live(
        qtbot, store, Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    assert controller.dispatch(SetHint(Hint.EXAMPLE, True), controller.revision)
    word_id = store.load_open().session.turn.word_id
    revision = controller.revision
    judge = live.judge
    assert judge is not None
    monkeypatch.setattr(live, "_ask_close", lambda: CloseChoice.SAVE)
    judge.close()
    assert home.isVisible()
    assert store.load_open().revision == revision + 1
    assert store.load_open().session.turn.word_id == word_id
    live.open(controller)
    assert live.judge is not None and live.student is not None
    assert store.load_open().revision == revision + 1
    assert store.load_open().session.turn.word_id == word_id
    assert live.student.clues[2].text() == ""
    store.close()


def test_end_and_cancel_close_paths_and_result_window_back(qtbot, tmp_path, monkeypatch):
    store = build_store(tmp_path)
    speaker = FakeSpeaker()
    controller = SessionController(store, speaker, ReverseShuffle())
    assert controller.start(Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    home = HomeWindow(store, controller, speaker, store.data_root, screens=())
    qtbot.addWidget(home)
    live = LiveCoordinator(home, store, speaker, store.data_root, screens=())
    home.sessionReady.connect(live.open)
    live.open(controller)
    assert controller.dispatch(Grade(False), controller.revision)
    assert controller.dispatch(Grade(False), controller.revision)
    assert live.results is not None and live.results.summary.text() == "No winner"
    live.results.finish_button.click()
    assert controller.status is None and home.isVisible()

    assert controller.start(Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    live.open(controller)
    monkeypatch.setattr(live, "_ask_close", lambda: CloseChoice.END)
    live.judge.close()
    assert controller.status == Status.RESULTS
    assert live.results is not None and "early" in live.results.summary.text().lower()
    live.results.close()
    assert live.judge is not None and live.judge.isVisible()
    live.results.finish_button.click()
    assert home.isVisible()

    second = SessionController(store, speaker, ReverseShuffle())
    assert second.start(Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    replacement_home = HomeWindow(store, second, speaker, store.data_root, screens=())
    qtbot.addWidget(replacement_home)
    second_live = LiveCoordinator(replacement_home, store, speaker, store.data_root, screens=())
    second_live.open(second)
    monkeypatch.setattr(second_live, "_ask_close", lambda: CloseChoice.CANCEL)
    second_live.judge.close()
    assert second.status is None
    assert replacement_home.isVisible()
    store.close()


def test_shortage_panel_refill_uses_fixed_level_and_commits_before_resume(qtbot, tmp_path, monkeypatch):
    store = build_store(tmp_path)
    speaker = FakeSpeaker()
    writer = SessionController(store, speaker, ReverseShuffle())
    assert writer.start(Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    saved = store.load_open()
    assert saved is not None
    shortage = replace(saved.session, status=Status.NEEDS_WORDS,
                       turn=replace(saved.session.turn, word_id=None))
    store.save_session(shortage, saved.revision, saved.id)
    controller = SessionController(store, speaker, ReverseShuffle())
    assert controller.resume()
    home = HomeWindow(store, controller, speaker, store.data_root, screens=())
    qtbot.addWidget(home)
    live = LiveCoordinator(home, store, speaker, store.data_root, screens=())
    live.open(controller)
    assert live.judge is not None
    assert live.judge.shortage.isVisible()
    def accept_word(dialog):
        dialog.saved_word = Word(999, "journey", 1, "A useful English description",
                                 "перевод слова", "Ученики обсудили перевод слова.")
        return dialog.DialogCode.Accepted

    monkeypatch.setattr("spelling_bee.ui.live.WordEditorDialog.exec", accept_word)
    live.judge.add_word_button.click()
    assert controller.status == Status.PLAYING
    assert live.student is not None and live.student.competitor.text() == "Asha"
    assert store.get_word(controller.current_views()[0].word.id).english == "journey"
    assert store.load_open().session.turn.word_id == controller.current_views()[0].word.id
    store.close()


def test_cross_round_undo_restores_previous_round_turn(qtbot, tmp_path, monkeypatch):
    store = build_store(tmp_path)
    _speaker, controller, _home, live = create_live(
        qtbot, store, Config((Player(1, "Asha"), Player(2, "Mila"), Player(3, "Noah")), (1, 2)))
    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.dispatch(Grade(True), controller.revision)
    assert controller.current_views()[0].round_number == 2
    assert controller.current_views()[0].current_player.name == "Asha"
    assert controller.can_undo
    prompts = []
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: prompts.append(_args[2]) or QMessageBox.StandardButton.No)
    live.judge._confirm_undo()
    assert "Noah" in prompts[0] and "round 1" in prompts[0].lower()
    assert controller.dispatch(Undo(), controller.revision)
    restored = controller.current_views()[0]
    assert restored.round_number == 1 and restored.current_player.name == "Noah"
    assert restored.elimination_rounds == ()
    assert live.student.clues[0].text() == ""
    store.close()


def test_screen_loss_locks_controls_and_requires_reopen(qtbot, tmp_path):
    store = build_store(tmp_path)
    speaker = FakeSpeaker()
    controller = SessionController(store, speaker, ReverseShuffle())
    assert controller.start(Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    home = HomeWindow(store, controller, speaker, store.data_root)
    qtbot.addWidget(home)
    live = LiveCoordinator(home, store, speaker, store.data_root)
    live.open(controller)
    assert live.judge is not None and live.student is not None and live._student_screen is not None
    assert controller.dispatch(SetHint(Hint.DEFINITION, True), controller.revision)
    live.screen_removed(live._student_screen)
    assert live.student is None
    assert live.judge.reopen_button.isVisible()
    assert not live.judge.correct_button.isEnabled()
    assert live.judge.hint_texts[0].text() == ""
    store.close()


def test_judge_keyboard_shortcuts_and_held_key_repeat_guard(qtbot, tmp_path):
    store = build_store(tmp_path)
    _speaker, controller, _home, live = create_live(
        qtbot, store, Config((Player(1, "Asha"), Player(2, "Mila")), (1,)))
    judge = live.judge
    assert judge is not None
    QTest.keyClick(judge, Qt.Key.Key_1)
    assert controller.current_views()[1].definition_en is not None
    qtbot.waitUntil(judge.replace_button.isEnabled, timeout=1500)
    old_word_id = store.load_open().session.turn.word_id
    QTest.keyClick(judge, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
    replaced = store.load_open().session.turn.word_id
    assert replaced != old_word_id
    assert judge.answer.text() == store.get_word(replaced).english
    assert live.student.clues[0].text() == ""
    qtbot.waitUntil(judge.correct_button.isEnabled, timeout=1500)
    before = len(store.load_open().session.decisions)
    repeat = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier,
                       "", True, 2)
    QCoreApplication.sendEvent(judge, repeat)
    assert len(store.load_open().session.decisions) == before
    QTest.keyClick(judge, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)
    assert len(store.load_open().session.decisions) == before + 1
    store.close()
