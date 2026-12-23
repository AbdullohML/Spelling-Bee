"""Private judge controls for the live competition."""

from __future__ import annotations

from typing import Mapping

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..models import Grade, Hint, Replace, SetHint, Status, Undo


class JudgeWindow(QMainWindow):
    actionRequested = Signal(object, int)
    playRequested = Signal()
    reopenRequested = Signal()
    closeRequested = Signal()
    addWordRequested = Signal()

    def __init__(self, parent: QWidget | None = None, level_names: Mapping[int, str] | None = None):
        super().__init__(parent)
        self.level_names = dict(level_names or {})
        self._allow_close = False
        self._revision: int | None = None
        self._accept_actions = True
        self._held_keys: set[int] = set()
        self.setWindowTitle("Spelling Bee — Judge")
        self.resize(940, 760)
        root = QWidget(self)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 20, 24, 20)
        self.setCentralWidget(root)

        self.header = QLabel()
        self.header.setObjectName("judgeHeader")
        self.header.setStyleSheet("font-size: 15pt; font-weight: 600")
        layout.addWidget(self.header)
        self.display_status = QLabel()
        self.display_status.setObjectName("displayStatus")
        self.display_status.setWordWrap(True)
        layout.addWidget(self.display_status)
        self.reopen_button = QPushButton("Reopen student view")
        self.reopen_button.setObjectName("reopenStudent")
        self.reopen_button.clicked.connect(self.reopenRequested)
        layout.addWidget(self.reopen_button)

        columns = QHBoxLayout()
        center = QVBoxLayout()
        self.competitor = QLabel()
        self.competitor.setObjectName("judgeCompetitor")
        self.competitor.setTextFormat(Qt.TextFormat.PlainText)
        self.competitor.setWordWrap(True)
        self.competitor.setStyleSheet("font-size: 22pt; font-weight: 700")
        center.addWidget(self.competitor)
        self.answer = QLabel()
        self.answer.setObjectName("judgeAnswer")
        self.answer.setTextFormat(Qt.TextFormat.PlainText)
        self.answer.setWordWrap(True)
        self.answer.setStyleSheet("font-size: 32pt; font-weight: 700; color: #1769aa")
        center.addWidget(self.answer)
        self.difficulty = QLabel()
        self.difficulty.setObjectName("judgeDifficulty")
        center.addWidget(self.difficulty)
        self.pronounce_button = QPushButton("Pronounce / Replay  ·  Space")
        self.pronounce_button.setObjectName("pronounceWord")
        self.pronounce_button.clicked.connect(self.playRequested)
        center.addWidget(self.pronounce_button)
        self.hint_buttons: list[QPushButton] = []
        self.hint_texts: list[QLabel] = []
        for index, hint in enumerate(Hint, 1):
            row = QHBoxLayout()
            button = QPushButton(f"Show clue {index}")
            button.setObjectName(f"toggleHint{index}")
            text = QLabel()
            text.setObjectName(f"judgeHint{index}")
            text.setTextFormat(Qt.TextFormat.PlainText)
            text.setWordWrap(True)
            text.setAccessibleName(f"Private clue {index}")
            row.addWidget(button)
            row.addWidget(text, 1)
            center.addLayout(row)
            button.clicked.connect(lambda _checked=False, kind=hint: self._request(
                SetHint(kind, kind not in self._revealed), require_attached=True))
            self.hint_buttons.append(button)
            self.hint_texts.append(text)
        self._revealed: frozenset[Hint] = frozenset()
        columns.addLayout(center, 3)

        lists = QVBoxLayout()
        for title, object_name in (("Pending", "pendingList"), ("Qualified", "qualifiedList"), ("Eliminated", "eliminatedList")):
            group = QGroupBox(title)
            group_layout = QVBoxLayout(group)
            label = QLabel()
            label.setObjectName(object_name)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setMinimumWidth(180)
            group_layout.addWidget(label)
            lists.addWidget(group)
            setattr(self, object_name, label)
        lists.addStretch(1)
        columns.addLayout(lists, 1)
        layout.addLayout(columns, 1)

        self.shortage = QLabel()
        self.shortage.setObjectName("shortagePanel")
        self.shortage.setStyleSheet("background: #fff2d7; padding: 12px; color: #573b00")
        self.shortage.setWordWrap(True)
        self.add_word_button = QPushButton("Add a replacement word…")
        self.add_word_button.setObjectName("addReplacementWord")
        self.add_word_button.clicked.connect(self.addWordRequested)
        shortage_row = QHBoxLayout()
        shortage_row.addWidget(self.shortage, 1)
        shortage_row.addWidget(self.add_word_button)
        layout.addLayout(shortage_row)
        self.problem = QLabel()
        self.problem.setObjectName("judgeProblem")
        self.problem.setWordWrap(True)
        layout.addWidget(self.problem)

        actions = QHBoxLayout()
        self.correct_button = QPushButton("Correct")
        self.correct_button.setObjectName("gradeCorrect")
        self.correct_button.setStyleSheet("background: #227247; min-height: 60px")
        self.incorrect_button = QPushButton("Incorrect")
        self.incorrect_button.setObjectName("gradeIncorrect")
        self.incorrect_button.setStyleSheet("background: #a83434; min-height: 60px")
        self.replace_button = QPushButton("Replace  ·  Ctrl+R")
        self.replace_button.setObjectName("replaceWord")
        self.undo_button = QPushButton("Undo  ·  Ctrl+Z")
        self.undo_button.setObjectName("undoDecision")
        for button in (self.correct_button, self.incorrect_button, self.replace_button, self.undo_button):
            button.setAutoDefault(False)
            button.setDefault(False)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.correct_button.clicked.connect(lambda: self._request(Grade(True), require_attached=True))
        self.incorrect_button.clicked.connect(lambda: self._request(Grade(False), require_attached=True))
        self.replace_button.clicked.connect(lambda: self._request(Replace(), require_attached=True))
        self.undo_button.clicked.connect(self._confirm_undo)

        self._cooldown = QTimer(self)
        self._cooldown.setSingleShot(True)
        self._cooldown.setInterval(max(400, QApplication.doubleClickInterval()))
        self._cooldown.timeout.connect(self._unlock_actions)
        self._attached = False
        self._view: JudgeView | None = None
        self._undo_available = False
        self._undo_target: tuple[str, int] | None = None
        self._build_menu()

    def _build_menu(self) -> None:
        menu = self.menuBar().addMenu("Competition")
        end_action = menu.addAction("End competition…")
        cancel_action = menu.addAction("Cancel competition…")
        end_action.triggered.connect(lambda: self._confirm_end(cancel=False))
        cancel_action.triggered.connect(lambda: self._confirm_end(cancel=True))

    def set_attached(self, attached: bool, message: str = "") -> None:
        self._attached = attached
        self.display_status.setText(message)
        self.reopen_button.setVisible(not attached)
        self._update_controls()

    def set_undo_available(self, available: bool, target: tuple[str, int] | None = None) -> None:
        self._undo_available = available
        self._undo_target = target
        self._update_controls()

    def render(self, view: JudgeView, revision: int) -> None:
        self._view = view
        self._revision = revision
        self._revealed = view.revealed
        self.header.setText(
            f"Round {view.round_number} of {view.round_total}  ·  "
            f"Turn {view.turn_number} of {view.turn_total}  ·  {view.remaining_count} remaining"
        )
        self.competitor.setText(view.current_player.name if view.current_player else "Competition results")
        word = view.word
        self.answer.setText(word.english if word else "")
        self.difficulty.setText(f"Difficulty: {self.level_names.get(word.level_id, str(word.level_id))}" if word else "")
        values = (word.definition_en, word.translation_ru, word.example_ru) if word else ("", "", "")
        for kind, button, label, value in zip(Hint, self.hint_buttons, self.hint_texts, values):
            visible = kind in view.revealed and bool(value)
            button.setText(f"Hide clue {list(Hint).index(kind) + 1}" if visible else f"Show clue {list(Hint).index(kind) + 1}")
            label.setText(value if visible else "")
            label.setToolTip(value if visible else "")
            label.setAccessibleDescription(value if visible else "")
        self.pendingList.setText("\n".join(player.name for player in view.pending) or "None")
        self.qualifiedList.setText("\n".join(player.name for player in view.qualified) or "None")
        self.eliminatedList.setText("\n".join(player.name for player in view.eliminated) or "None")
        self.shortage.setVisible(view.status == Status.NEEDS_WORDS)
        self.add_word_button.setVisible(view.status == Status.NEEDS_WORDS)
        if view.status == Status.NEEDS_WORDS:
            self.shortage.setText("This round needs another word. Add a new word at this difficulty to continue.")
        self._update_controls()

    def _update_controls(self) -> None:
        playing = self._view is not None and self._view.status == Status.PLAYING
        enabled = self._attached and playing and self._accept_actions
        self.pronounce_button.setEnabled(enabled)
        for button in self.hint_buttons:
            button.setEnabled(enabled)
        self.correct_button.setEnabled(enabled)
        self.incorrect_button.setEnabled(enabled)
        self.replace_button.setEnabled(enabled)
        self.undo_button.setEnabled(self._attached and self._undo_available and self._accept_actions)
        self.add_word_button.setEnabled(self._view is not None and self._view.status == Status.NEEDS_WORDS)

    def _request(self, action: object, require_attached: bool = False) -> None:
        if self._revision is None or not self._accept_actions or (require_attached and not self._attached):
            return
        if isinstance(action, Undo) and self._view is not None:
            name, round_number = self._undo_target or ("the competitor", self._view.round_number)
            answer = QMessageBox.question(
                self, "Undo last decision",
                f"Undo the last decision for {name} in round {round_number} and restore their turn?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._accept_actions = False
        self._update_controls()
        self.actionRequested.emit(action, self._revision)
        self._cooldown.start(max(400, QApplication.doubleClickInterval()))

    def _confirm_undo(self) -> None:
        if self._undo_available:
            self._request(Undo(), require_attached=True)

    def _confirm_end(self, *, cancel: bool) -> None:
        title = "Cancel competition" if cancel else "End competition"
        message = ("Cancel and close this competition without results?" if cancel
                   else "End now and show incomplete results?")
        answer = QMessageBox.question(
            self, title, message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes and self._revision is not None:
            self.actionRequested.emit(Cancel() if cancel else End(), self._revision)

    def _unlock_actions(self) -> None:
        self._accept_actions = True
        self._update_controls()

    def report_problem(self, message: str) -> None:
        self.problem.setText(message)

    def allow_close(self) -> None:
        self._allow_close = True

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._allow_close:
            event.accept()
        else:
            event.ignore()
            self.closeRequested.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.isAutoRepeat() or event.key() in self._held_keys:
            event.accept()
            return
        self._held_keys.add(event.key())
        modifiers = event.modifiers()
        if event.key() == Qt.Key.Key_Space and modifiers == Qt.KeyboardModifier.NoModifier:
            self.playRequested.emit()
        elif event.key() in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3) and modifiers == Qt.KeyboardModifier.NoModifier:
            index = event.key() - Qt.Key.Key_1
            if self._attached and self._revision is not None and self._accept_actions:
                kind = list(Hint)[index]
                self._request(SetHint(kind, kind not in self._revealed), require_attached=True)
        elif modifiers & Qt.KeyboardModifier.ControlModifier:
            if event.key() == Qt.Key.Key_Right:
                self._request(Grade(True), require_attached=True)
            elif event.key() == Qt.Key.Key_Left:
                self._request(Grade(False), require_attached=True)
            elif event.key() == Qt.Key.Key_R:
                self._request(Replace(), require_attached=True)
            elif event.key() == Qt.Key.Key_Z:
                self._confirm_undo()
            else:
                super().keyPressEvent(event)
                return
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if not event.isAutoRepeat():
            self._held_keys.discard(event.key())
        super().keyReleaseEvent(event)
