"""Application identity, paths, and initial desktop entry point."""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path
from typing import Sequence

from PySide6.QtCore import QCoreApplication, QLockFile, QObject, QStandardPaths, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QMessageBox

from .storage import Store
from .audio import Speaker
from .controller import SessionController
from .ui.home import HomeWindow
from .ui.live import LiveCoordinator
from .ui.theme import apply_theme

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


def open_store(root: Path) -> Store:
    """Initialize the profile and supply starter words only on first creation."""
    from .seed import starter_words
    store = Store(root)
    try:
        store.initialize(starter_words() if not store.path.exists() else ())
    except Exception:
        store.close()
        raise
    return store


def acquire_profile_lock(root: Path) -> QLockFile:
    """Prevent a second process from owning a profile at the same time."""
    profile = Path(root)
    profile.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(profile / "profile.lock"))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(0):
        raise RuntimeError("This profile is already open in another Spelling Bee window")
    return lock


def create_session_controller(store: Store, speaker: Speaker, parent: QObject | None = None) -> SessionController:
    """Wire the single profile controller for the application lifetime."""
    return SessionController(store, speaker, parent=parent)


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

    root = data_root()
    apply_theme(app)
    lock: QLockFile | None = None
    try:
        lock = acquire_profile_lock(root)
        store = open_store(root)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        if lock is not None:
            lock.unlock()
        QMessageBox.critical(None, "Spelling Bee could not open", f"Profile: {root}\n\n{exc}")
        return 1
    app.aboutToQuit.connect(store.close)
    app.aboutToQuit.connect(lock.unlock)
    settings = store.load_settings()
    speaker = Speaker(data_root=root, voice=str(settings["voice"]), rate=float(settings["rate"]))
    controller = create_session_controller(store, speaker, app)
    window = HomeWindow(store, controller, speaker, root)
    live = LiveCoordinator(window, store, speaker, root)
    window.sessionReady.connect(live.open)
    QGuiApplication.instance().screenRemoved.connect(live.screen_removed)
    window.show()
    return app.exec()
