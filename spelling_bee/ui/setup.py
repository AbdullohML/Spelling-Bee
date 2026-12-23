"""Competition roster, rounds, capacity check, and start confirmation."""

from __future__ import annotations

from collections import Counter
from typing import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..controller import SessionController
from ..models import Config, Player
from ..rules import RuleError, shortages, validate_config
from ..storage import StorageError, Store
from .screens import display_options


class SetupDialog(QDialog):
    sessionStarted = Signal(object)

    def __init__(self, store: Store, controller: SessionController,
                 parent: QWidget | None = None, screens: Iterable[QScreen] | None = None):
        super().__init__(parent)
        self.store = store
        self.controller = controller
        self.levels = store.list_levels()
        self._screen_options = display_options(screens)
        self.setWindowTitle("Set up competition")
        self.resize(760, 600)
        root = QVBoxLayout(self)
        columns = QHBoxLayout()

        roster_group = QGroupBox("Competitors")
        roster_layout = QVBoxLayout(roster_group)
        count_row = QHBoxLayout()
        count_row.addWidget(QLabel("Number of competitors"))
        self.competitor_count = QSpinBox()
        self.competitor_count.setObjectName("competitorCount")
        self.competitor_count.setRange(2, 100)
        self.competitor_count.setValue(2)
        count_row.addWidget(self.competitor_count)
        roster_layout.addLayout(count_row)
        self.roster_scroll = QScrollArea()
        self.roster_scroll.setWidgetResizable(True)
        self.roster_content = QWidget()
        self.roster_layout = QVBoxLayout(self.roster_content)
        self.roster_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.roster_scroll.setWidget(self.roster_content)
        roster_layout.addWidget(self.roster_scroll, 1)
        self.name_error = QLabel()
        self.name_error.setObjectName("rosterError")
        self.name_error.setStyleSheet("color: #a32222")
        self.name_error.setWordWrap(True)
        roster_layout.addWidget(self.name_error)
        columns.addWidget(roster_group, 1)

        rounds_group = QGroupBox("Rounds")
        rounds_layout = QVBoxLayout(rounds_group)
        rounds_count_row = QHBoxLayout()
        rounds_count_row.addWidget(QLabel("Number of rounds"))
        self.round_count = QSpinBox()
        self.round_count.setObjectName("roundCount")
        self.round_count.setRange(1, 20)
        self.round_count.setValue(min(3, max(1, len(self.levels))))
        rounds_count_row.addWidget(self.round_count)
        rounds_layout.addLayout(rounds_count_row)
        self.round_scroll = QScrollArea()
        self.round_scroll.setWidgetResizable(True)
        self.round_content = QWidget()
        self.round_layout = QVBoxLayout(self.round_content)
        self.round_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.round_scroll.setWidget(self.round_content)
        rounds_layout.addWidget(self.round_scroll, 1)
        self.availability = QLabel()
        self.availability.setObjectName("wordAvailability")
        self.availability.setWordWrap(True)
        rounds_layout.addWidget(self.availability)
        self.level_error = QLabel()
        self.level_error.setObjectName("roundError")
        self.level_error.setStyleSheet("color: #a32222")
        self.level_error.setWordWrap(True)
        rounds_layout.addWidget(self.level_error)
        columns.addWidget(rounds_group, 1)
        root.addLayout(columns, 1)

        options_row = QFormLayout()
        self.display = QComboBox()
        self.display.setObjectName("setupDisplay")
        self.display.addItem("Default display", None)
        for option in self._screen_options:
            self.display.addItem(option.label, option.key)
        settings = store.load_settings()
        preferred_display = settings["preferred_display"]
        display_index = self.display.findData(preferred_display)
        missing_display = preferred_display is not None and display_index < 0
        self.display.setCurrentIndex(max(0, display_index))
        options_row.addRow("Student display", self.display)
        self.fullscreen = QCheckBox("Use fullscreen for the student view")
        self.fullscreen.setObjectName("setupFullscreen")
        self.fullscreen.setChecked(bool(settings["fullscreen"]))
        options_row.addRow("Display mode", self.fullscreen)
        root.addLayout(options_row)
        self.status = QLabel()
        self.status.setObjectName("setupStatus")
        self.status.setWordWrap(True)
        if missing_display:
            self.status.setText("The saved display is unavailable; the default display will be used.")
        elif not self._screen_options:
            self.status.setText("No additional display was found; the student view can use windowed rehearsal.")
        root.addWidget(self.status)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.start_button = self.buttons.addButton("Start competition", QDialogButtonBox.ButtonRole.AcceptRole)
        self.start_button.setObjectName("startCompetition")
        self.start_button.setMinimumHeight(48)
        self.buttons.accepted.connect(self._start)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        self.roster_fields: list[QLineEdit] = []
        self.level_combos: list[QComboBox] = []
        self.competitor_count.valueChanged.connect(self._rebuild_roster)
        self.round_count.valueChanged.connect(self._rebuild_rounds)
        self._rebuild_roster()
        self._rebuild_rounds()
        self.controller.problem.connect(self._controller_problem)

    @staticmethod
    def _clear(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _rebuild_roster(self, *_args: object) -> None:
        previous = [field.text() for field in self.roster_fields]
        self._clear(self.roster_layout)
        self.roster_fields = []
        for index in range(self.competitor_count.value()):
            row = QWidget(self.roster_content)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(QLabel(str(index + 1)))
            name = QLineEdit(previous[index] if index < len(previous) else f"Competitor {index + 1}")
            name.setObjectName(f"competitorName{index + 1}")
            name.textChanged.connect(self._update_validation)
            row_layout.addWidget(name, 1)
            self.roster_layout.addWidget(row)
            self.roster_fields.append(name)
        self._update_validation()

    def _rebuild_rounds(self, *_args: object) -> None:
        previous = [combo.currentData() for combo in self.level_combos]
        self._clear(self.round_layout)
        self.level_combos = []
        for index in range(self.round_count.value()):
            row = QWidget(self.round_content)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(QLabel(f"Round {index + 1}"))
            level_combo = QComboBox()
            level_combo.setObjectName(f"roundLevel{index + 1}")
            for level in self.levels:
                level_combo.addItem(level.name, level.id)
            selected = previous[index] if index < len(previous) else self.levels[index % len(self.levels)].id
            level_combo.setCurrentIndex(max(0, level_combo.findData(selected)))
            level_combo.currentIndexChanged.connect(self._update_validation)
            row_layout.addWidget(level_combo, 1)
            self.round_layout.addWidget(row)
            self.level_combos.append(level_combo)
        self._update_validation()

    def _config(self) -> Config:
        players = tuple(Player(index, field.text().strip())
                        for index, field in enumerate(self.roster_fields, 1))
        round_levels = tuple(int(combo.currentData()) for combo in self.level_combos)
        return Config(players, round_levels)

    def _update_validation(self, *_args: object) -> None:
        self.name_error.clear()
        self.level_error.clear()
        valid = True
        try:
            config = self._config()
            validate_config(config)
        except (RuleError, TypeError, ValueError) as exc:
            message = str(exc)
            target = self.name_error if "Competitor" in message or "competitor" in message or "Players" in message else self.level_error
            target.setText(message)
            valid = False
            config = None

        if config is not None:
            word_ids = self.store.ids_by_level()
            counts = {level.id: len(word_ids.get(level.id, ())) for level in self.levels}
            needed = Counter(config.round_levels)
            self.availability.setText("Word supply by level: " + " · ".join(
                f"{level.name}: need {len(config.players) * needed[level.id]}, available {counts[level.id]}"
                for level in self.levels))
            deficits = shortages(config, counts)
            if deficits:
                names = {level.id: level.name for level in self.levels}
                self.level_error.setText("Add more words before starting: " + ", ".join(
                    f"{amount} more {names[level]}" for level, amount in deficits.items()))
                valid = False
        else:
            self.availability.clear()
        self.start_button.setEnabled(valid)

    def _controller_problem(self, message: str) -> None:
        self.status.setText(message)

    def _start(self) -> None:
        if not self.start_button.isEnabled():
            return
        try:
            self.store.save_settings({
                "preferred_display": self.display.currentData(),
                "fullscreen": self.fullscreen.isChecked(),
            })
        except (StorageError, OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        if self.controller.start(self._config()):
            self.sessionStarted.emit(self.controller)
            self.accept()
