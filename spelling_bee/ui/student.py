"""Answer-free public projection shown to competitors."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeyEvent
from PySide6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from ..models import OutcomeKind
from ..views import StudentView


class StudentWindow(QWidget):
    displayLost = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Window)
        self._allow_close = False
        self.setWindowTitle("Competition")
        self.setMinimumSize(480, 360)
        self.setStyleSheet("""
            QWidget { background: #101b2d; color: #f5f8fc; }
            QLabel { background: transparent; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 36, 28)
        layout.setSpacing(18)
        self.header = QLabel()
        self.header.setObjectName("studentHeader")
        self.header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.header.setStyleSheet("font-size: 20pt; color: #c8d7e8")
        layout.addWidget(self.header)
        self.competitor = QLabel()
        self.competitor.setObjectName("studentCompetitor")
        self.competitor.setTextFormat(Qt.TextFormat.PlainText)
        self.competitor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.competitor.setWordWrap(True)
        self.competitor.setAccessibleName("Current competitor")
        self.competitor.setStyleSheet("font-size: 52pt; font-weight: 700; color: white")
        layout.addWidget(self.competitor, 2)
        clues = QGridLayout()
        clues.setSpacing(14)
        self.clues: list[QLabel] = []
        for index in range(3):
            region = QWidget(self)
            region.setStyleSheet("background: #1c2d44; border-radius: 10px")
            region_layout = QVBoxLayout(region)
            number = QLabel(str(index + 1))
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setStyleSheet("font-size: 16pt; color: #8ebce7")
            text = QLabel()
            text.setObjectName(f"studentClue{index + 1}")
            text.setTextFormat(Qt.TextFormat.PlainText)
            text.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text.setWordWrap(True)
            text.setAccessibleName(f"Clue {index + 1}")
            text.setStyleSheet("font-size: 28pt; color: white")
            region_layout.addWidget(number)
            region_layout.addWidget(text, 1)
            clues.addWidget(region, 0, index)
            self.clues.append(text)
        layout.addLayout(clues, 2)
        self.outcome = QLabel()
        self.outcome.setObjectName("studentOutcome")
        self.outcome.setTextFormat(Qt.TextFormat.PlainText)
        self.outcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.outcome.setWordWrap(True)
        self.outcome.setStyleSheet("font-size: 28pt; font-weight: 700; color: #9be3ba")
        layout.addWidget(self.outcome)
        self.resize(1000, 700)

    def render(self, view: StudentView) -> None:
        self.header.setText(f"Round {view.round_number} of {view.round_total}  ·  {view.remaining_count} remaining")
        self.competitor.setText(view.competitor_label or "")
        for label, text in zip(self.clues, (view.definition_en, view.translation_ru, view.example_ru)):
            label.setText(text or "")
            label.setAccessibleDescription("")
            label.setToolTip("")
        outcome = view.outcome
        if outcome is None:
            self.outcome.clear()
        elif outcome.kind == OutcomeKind.WINNER:
            self.outcome.setText(f"Winner: Competitor {outcome.player_ids[0]}")
        elif outcome.kind == OutcomeKind.SHARED:
            self.outcome.setText("Shared result: " + ", ".join(f"Competitor {pid}" for pid in outcome.player_ids))
        elif outcome.kind == OutcomeKind.NONE:
            self.outcome.setText("No winner")
        else:
            self.outcome.setText("Competition ended")

    def allow_close(self) -> None:
        self._allow_close = True

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._allow_close:
            event.accept()
            return
        self.displayLost.emit()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.isAutoRepeat():
            event.accept()
            return
        if event.key() == Qt.Key.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.showNormal()
            event.accept()
            return
        super().keyPressEvent(event)
