"""Persistent voice, rate, and display preferences."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..audio import Speaker
from ..storage import StorageError, Store
from .screens import display_options


class SettingsDialog(QDialog):
    def __init__(self, store: Store, speaker: Speaker, parent: QWidget | None = None,
                 screens: Iterable[QScreen] | None = None):
        super().__init__(parent)
        self.store = store
        self.speaker = speaker
        self.setWindowTitle("Settings")
        self.setMinimumWidth(460)
        self._settings = store.load_settings()
        self._original_voice = speaker.selected_voice
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.voice = QComboBox()
        self.voice.setObjectName("preferredVoice")
        self.voice.addItem("Auto (recommended)", "Auto")
        self._voice_names = {"Auto"}
        for name in speaker.neural_voices():
            self.voice.addItem(name, name)
            self._voice_names.add(name)
        for voice in speaker.voices():
            if voice.locale().name().lower().startswith("en") and voice.name() not in self._voice_names:
                self.voice.addItem(f"{voice.name()} ({voice.locale().name()})", voice.name())
                self._voice_names.add(voice.name())
        preferred_voice = str(self._settings["voice"])
        voice_index = self.voice.findData(preferred_voice)
        missing_voice = voice_index < 0
        self.voice.setCurrentIndex(max(0, voice_index))
        form.addRow("English voice", self.voice)

        self.rate = QSlider(Qt.Orientation.Horizontal)
        self.rate.setObjectName("speechRate")
        self.rate.setRange(-35, 25)
        self.rate.setTickInterval(10)
        self.rate.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.rate.setValue(round(float(self._settings["rate"]) * 100))
        self.rate_label = QLabel()
        self.rate.valueChanged.connect(self._update_rate_label)
        self._update_rate_label(self.rate.value())
        rate_row = QWidget(self)
        rate_layout = QVBoxLayout(rate_row)
        rate_layout.setContentsMargins(0, 0, 0, 0)
        rate_layout.addWidget(self.rate)
        rate_layout.addWidget(self.rate_label)
        form.addRow("Speech speed", rate_row)

        self.display = QComboBox()
        self.display.setObjectName("preferredDisplay")
        self.display.addItem("Default display", None)
        options = display_options(screens)
        self._display_keys = {option.key for option in options}
        for option in options:
            self.display.addItem(option.label, option.key)
        preferred_display = self._settings["preferred_display"]
        display_index = self.display.findData(preferred_display)
        missing_display = preferred_display is not None and display_index < 0
        self.display.setCurrentIndex(max(0, display_index))
        form.addRow("Preferred display", self.display)

        self.fullscreen = QCheckBox("Open the student view fullscreen when available")
        self.fullscreen.setObjectName("studentFullscreen")
        self.fullscreen.setChecked(bool(self._settings["fullscreen"]))
        form.addRow("Student view", self.fullscreen)
        layout.addLayout(form)

        controls = QVBoxLayout()
        self.test_voice = QPushButton("Test voice")
        self.test_voice.setObjectName("testVoice")
        self.test_voice.clicked.connect(self._test_voice)
        controls.addWidget(self.test_voice)
        self.status = QLabel()
        self.status.setObjectName("settingsStatus")
        self.status.setWordWrap(True)
        notices = []
        if not speaker.voices() and not speaker.neural_voices():
            notices.append("No installed local English voice is available; Auto uses offline eSpeak NG when bundled.")
        if missing_voice:
            notices.append("The saved voice is unavailable; Auto will be used.")
        if missing_display:
            notices.append("The saved display is unavailable; the default display will be used.")
        if not self._display_keys:
            notices.append("No display information is available; the default display will be used.")
        self.status.setText(" ".join(notices))
        controls.addWidget(self.status)
        layout.addLayout(controls)
        self.speaker.error.connect(self._audio_error)
        self.speaker.finished.connect(self._audio_finished)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("saveSettings")
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _update_rate_label(self, value: int) -> None:
        label = "Slower" if value < -5 else "Faster" if value > 5 else "Normal"
        self.rate_label.setText(f"{label} ({value / 100:+.2f})")

    def _selected_voice(self) -> str:
        return str(self.voice.currentData())

    def _test_voice(self) -> None:
        voice = self._selected_voice()
        if not self.speaker.set_voice(voice):
            self.status.setText("That installed voice is no longer available. Auto will be used.")
            self.speaker.set_voice("Auto")
        self.status.setText("Playing a short voice preview…")
        self.speaker.play("Spelling Bee", rate=self.rate.value() / 100)

    def _audio_error(self, message: str) -> None:
        self.status.setText(message)

    def _audio_finished(self) -> None:
        self.status.setText("Voice preview finished.")

    def _save(self) -> None:
        voice = self._selected_voice()
        if not self.speaker.set_voice(voice):
            self.status.setText("That installed voice is no longer available. Select Auto or another voice.")
            return
        try:
            self.store.save_settings({
                "voice": voice,
                "rate": self.rate.value() / 100,
                "preferred_display": self.display.currentData(),
                "fullscreen": self.fullscreen.isChecked(),
            })
        except (StorageError, OSError, ValueError) as exc:
            self.speaker.set_voice(self._original_voice)
            self.status.setText(str(exc))
            return
        self.speaker.default_rate = self.rate.value() / 100
        self.accept()

    def reject(self) -> None:
        self.speaker.set_voice(self._original_voice)
        super().reject()
