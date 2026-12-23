"""Judge-only results, standings, undo, and finish controls."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..models import OutcomeKind
from ..views import JudgeView


class ResultsWindow(QWidget):
    undoRequested = Signal()
    finishRequested = Signal()
    reopenRequested = Signal()
    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Window)
        self._allow_close = False
        self.setWindowTitle("Competition results")
        self.resize(640, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        self.title = QLabel("Results")
        self.title.setObjectName("resultsTitle")
        self.title.setStyleSheet("font-size: 24pt; font-weight: 700")
        layout.addWidget(self.title)
        self.summary = QLabel()
        self.summary.setObjectName("resultsSummary")
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-size: 17pt")
        layout.addWidget(self.summary)
        self.standings = QLabel()
        self.standings.setObjectName("resultsStandings")
        self.standings.setWordWrap(True)
        self.standings.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.standings, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.reopen_button = QPushButton("Reopen student view")
        self.reopen_button.setObjectName("reopenStudentFromResults")
        self.reopen_button.clicked.connect(self.reopenRequested)
        layout.addWidget(self.reopen_button)
        buttons = QHBoxLayout()
        self.undo_button = QPushButton("Undo last decision")
        self.undo_button.setObjectName("undoResult")
        self.finish_button = QPushButton("Finish and return home")
        self.finish_button.setObjectName("finishCompetition")
        self.finish_button.setMinimumHeight(56)
        buttons.addWidget(self.undo_button)
        buttons.addWidget(self.finish_button)
        layout.addLayout(buttons)
        self.undo_button.clicked.connect(self.undoRequested)
        self.finish_button.clicked.connect(self.finishRequested)
        self.resize(640, 560)

    def render(self, view: JudgeView, undo_available: bool, student_attached: bool) -> None:
        outcome = view.outcome
        players = {player.id: player.name for player in (*view.qualified, *view.pending, *view.eliminated)}
        if outcome is None:
            self.summary.setText("Competition in progress")
        elif outcome.kind == OutcomeKind.WINNER:
            winner = players.get(outcome.player_ids[0], f"Competitor {outcome.player_ids[0]}")
            self.summary.setText(f"Winner: {winner}")
        elif outcome.kind == OutcomeKind.SHARED:
            self.summary.setText("Shared result: " + ", ".join(
                players.get(pid, f"Competitor {pid}") for pid in outcome.player_ids))
        elif outcome.kind == OutcomeKind.NONE:
            self.summary.setText("No winner")
        else:
            self.summary.setText("Competition ended early")
        still_competing = outcome.player_ids if outcome and outcome.kind == OutcomeKind.INCOMPLETE else tuple(
            player.id for player in view.qualified)
        still_names = ", ".join(players.get(pid, f"Competitor {pid}") for pid in still_competing) or "none"
        eliminated = ", ".join(f"{player.name} — Round {round_number}"
                                for player, round_number in view.elimination_rounds) or "none"
        sections = [f"Still competing: {still_names}", f"Eliminated by round: {eliminated}"]
        self.standings.setText("\n\n".join(sections))
        self.undo_button.setEnabled(undo_available)
        self.reopen_button.setVisible(not student_attached)

    def allow_close(self) -> None:
        self._allow_close = True

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._allow_close:
            event.accept()
        else:
            event.ignore()
            self.closeRequested.emit()
