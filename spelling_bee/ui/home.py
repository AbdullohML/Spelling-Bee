"""Home navigation and saved-competition recovery actions."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..audio import Speaker
from ..controller import SessionController
from ..storage import StorageError, Store
from .admin import AdminWindow
from .settings import SettingsDialog
from .setup import SetupDialog


class HomeWindow(QMainWindow):
    """Single navigation point; committed sessions leave through sessionReady."""

    sessionReady = Signal(object)
    administrationClosed = Signal()

    def __init__(self, store: Store, controller: SessionController, speaker: Speaker,
                 data_root: Path, parent: QWidget | None = None,
                 screens: Iterable[QScreen] | None = None):
        super().__init__(parent)
        self.store = store
        self.controller = controller
        self.speaker = speaker
        self.data_root = Path(data_root)
        self.screens = screens
        self._admin: AdminWindow | None = None
        self.setWindowTitle("Spelling Bee")
        self.resize(640, 560)
        root = QWidget(self)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(48, 32, 48, 32)
        self.setCentralWidget(root)

        title = QLabel("Spelling Bee")
        title.setObjectName("homeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 26pt; font-weight: 700")
        layout.addWidget(title)
        subtitle = QLabel("Offline spelling competition")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)

        self.recovery = QGroupBox("Saved competition")
        recovery_layout = QVBoxLayout(self.recovery)
        self.recovery_details = QLabel()
        self.recovery_details.setObjectName("recoveryDetails")
        self.recovery_details.setWordWrap(True)
        recovery_layout.addWidget(self.recovery_details)
        recovery_buttons = QHBoxLayout()
        self.resume_button = QPushButton("Resume")
        self.resume_button.setObjectName("resumeCompetition")
        self.discard_button = QPushButton("Discard…")
        self.discard_button.setObjectName("discardCompetition")
        recovery_buttons.addWidget(self.resume_button)
        recovery_buttons.addWidget(self.discard_button)
        recovery_layout.addLayout(recovery_buttons)
        layout.addWidget(self.recovery)

        self.start_button = QPushButton("Start competition")
        self.start_button.setObjectName("startFromHome")
        self.words_button = QPushButton("Word administration")
        self.words_button.setObjectName("openAdministration")
        self.settings_button = QPushButton("Settings")
        self.settings_button.setObjectName("openSettings")
        self.exit_button = QPushButton("Exit")
        self.exit_button.setObjectName("exitApplication")
        for button in (self.start_button, self.words_button, self.settings_button, self.exit_button):
            layout.addWidget(button)
        self.status = QLabel()
        self.status.setObjectName("homeStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addStretch(1)

        self.start_button.clicked.connect(self._open_setup)
        self.words_button.clicked.connect(self._open_admin)
        self.settings_button.clicked.connect(self._open_settings)
        self.exit_button.clicked.connect(self.close)
        self.resume_button.clicked.connect(self._resume)
        self.discard_button.clicked.connect(self._discard)
        self.controller.problem.connect(self._show_problem)
        self.controller.sessionClosed.connect(self.refresh)
        self.refresh()

    @staticmethod
    def _saved_time(value: str) -> str:
        try:
            timestamp = datetime.fromisoformat(value).astimezone()
            return timestamp.strftime("%Y-%m-%d %H:%M")
        except (ValueError, OverflowError):
            return "time unavailable"

    def refresh(self, *_args: object) -> None:
        self.status.clear()
        try:
            saved = self.store.load_open()
        except (StorageError, OSError, sqlite3.Error) as exc:
            self.recovery.show()
            self.recovery_details.setText(f"The saved competition could not be read. Keep the profile for recovery. {exc}")
            self.resume_button.setEnabled(False)
            self.discard_button.setEnabled(False)
            self.start_button.setEnabled(False)
            return
        active = self.controller.status is not None
        self.recovery.setVisible(saved is not None)
        self.start_button.setEnabled(saved is None and not active)
        if saved is None:
            return
        session = saved.session
        if active:
            state = "Ready to continue" if session.status.value == "playing" else session.status.value.replace("_", " ").title()
        else:
            state = session.status.value.replace("_", " ").title()
        self.recovery_details.setText(
            f"{state} · Round {session.turn.round_index + 1} of {len(session.config.round_levels)} · "
            f"Last saved {self._saved_time(saved.updated_utc)}"
        )
        self.resume_button.setText("Continue competition" if active else "Resume")
        self.resume_button.setEnabled(True)
        self.discard_button.setEnabled(True)

    def _open_setup(self) -> None:
        dialog = SetupDialog(self.store, self.controller, self, self.screens)
        dialog.sessionStarted.connect(self._session_ready)
        dialog.exec()
        self.refresh()

    def _open_admin(self) -> None:
        if self._admin is not None:
            self._admin.raise_()
            self._admin.activateWindow()
            return
        self._admin = AdminWindow(self.store, self.data_root, self.speaker, self)
        self._admin.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._admin.destroyed.connect(self._admin_closed)
        self.hide()
        self._admin.show()

    def _admin_closed(self, *_args: object) -> None:
        self._admin = None
        self.show()
        self.raise_()
        self.activateWindow()
        self.administrationClosed.emit()

    def _open_settings(self) -> None:
        SettingsDialog(self.store, self.speaker, self, self.screens).exec()

    def _resume(self) -> None:
        if self.controller.status is None and not self.controller.resume():
            return
        self._session_ready(self.controller)

    def _discard(self) -> None:
        result = QMessageBox.question(
            self, "Discard competition", "Discard this saved competition? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result == QMessageBox.StandardButton.Yes and self.controller.discard():
            self.refresh()

    def _session_ready(self, controller: SessionController) -> None:
        self.refresh()
        self.sessionReady.emit(controller)

    def _show_problem(self, message: str) -> None:
        self.status.setText(message)
