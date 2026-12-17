"""Application identity, paths, and initial desktop entry point."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Sequence

from PySide6.QtCore import QCoreApplication, QStandardPaths, Qt
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow

APP_NAME = "SpellingBee"


def configure_identity() -> None:
    """Set the name before resolving Qt's application data location."""
    QCoreApplication.setOrganizationName("")
    QCoreApplication.setApplicationName(APP_NAME)


def data_root(override: Path | None = None) -> Path:
    """Find the writable user profile without creating it during startup."""
    if override is not None:
        return Path(override).expanduser().resolve()
    configured = os.environ.get("SPELLING_BEE_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    configure_identity()
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    if not location:
        raise RuntimeError("No application data location is available")
    return Path(location)


def resource_path(*parts: str) -> Path:
    """Find a bundled resource independent of the working directory."""
    if not parts or any(not part or part in (".", "..") or "/" in part or chr(92) in part for part in parts):
        raise ValueError("Expected simple resource path components")
    return Path(__file__).resolve().parent.joinpath("resources", *parts)


def create_window() -> QMainWindow:
    window = QMainWindow()
    window.setWindowTitle("Spelling Bee")
    window.resize(720, 480)
    message = QLabel("Spelling Bee")
    message.setObjectName("homeTitle")
    message.setAlignment(Qt.AlignmentFlag.AlignCenter)
    window.setCentralWidget(message)
    return window


def main(argv: Sequence[str] | None = None) -> int:
    configure_identity()
    app = QApplication(list(argv) if argv is not None else sys.argv)
    configure_identity()
    window = create_window()
    window.show()
    return app.exec()
