"""Application identity, paths, and initial desktop entry point."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import wave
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


def self_test() -> int:
    """Validate the frozen bundle without writing beside the installation."""
    try:
        app = QApplication([APP_NAME])
        from PySide6.QtTextToSpeech import QTextToSpeech
        from .seed import starter_words

        csv_path = resource_path("words.csv")
        espeak = resource_path("native", "espeak-ng", "espeak-ng.exe")
        piper = resource_path("native", "piper", "piper.exe")
        model = resource_path("native", "piper", "en_US-ljspeech-high.onnx")
        if not all(path.is_file() for path in (csv_path, espeak, piper, model)):
            raise RuntimeError("Bundled starter words or offline speech assets are missing")
        with tempfile.TemporaryDirectory(prefix="spelling-bee-self-test-") as temporary:
            root = Path(temporary)
            store = Store(root)
            try:
                store.initialize(starter_words())
                word_count = len(store.list_words())
                if word_count < 90:
                    raise RuntimeError("The packaged starter catalog is incomplete")
                store.save_settings({
                    "voice": "Auto",
                    "rate": 0.15,
                    "preferred_display": None,
                    "fullscreen": False,
                })
                store.close()

                store = Store(root)
                store.initialize(starter_words())
                if len(store.list_words()) != word_count:
                    raise RuntimeError("Reopening the temporary profile changed the starter catalog")
                if store.load_settings()["rate"] != 0.15:
                    raise RuntimeError("Temporary preference did not survive reopening the profile")
            finally:
                store.close()

            output = root / "offline-probe.wav"
            result = subprocess.run(
                [str(espeak), f"--path={espeak.parent}", "-v", "en-us", "--stdin", "-w", str(output)],
                input=b"unpredictable", capture_output=True, timeout=20, check=False,
            )
            if result.returncode != 0 or not output.is_file():
                detail = result.stderr.decode("utf-8", errors="replace")[-2000:]
                raise RuntimeError(f"Bundled offline speech failed: {detail}")
            with wave.open(str(output), "rb") as audio:
                if audio.getnframes() < 1 or audio.getframerate() < 8000 or audio.getcomptype() != "NONE":
                    raise RuntimeError("Bundled offline speech did not create valid PCM")
            neural_output = root / "neural-probe.wav"
            result = subprocess.run(
                [str(piper), "--model", str(model), "--output_file", str(neural_output),
                 "--espeak_data", str(piper.parent / "espeak-ng-data")],
                input=b"unpredictable\n", capture_output=True, timeout=60, check=False,
            )
            if result.returncode != 0 or not neural_output.is_file():
                detail = result.stderr.decode("utf-8", errors="replace")[-2000:]
                raise RuntimeError(f"Bundled neural speech failed: {detail}")
            with wave.open(str(neural_output), "rb") as audio:
                if audio.getnframes() < 1 or audio.getframerate() < 8000 or audio.getcomptype() != "NONE":
                    raise RuntimeError("Bundled neural speech did not create valid PCM")
        engines = QTextToSpeech.availableEngines()
        _self_test_log(f"Qt speech engines: {engines}")
        _self_test_log("Packaged resources, temporary profile, preferences, Qt, neural and offline PCM passed.")
        app.quit()
        return 0
    except Exception as exc:
        _self_test_log(f"Spelling Bee self-test failed: {exc}", error=True)
        return 1


def _self_test_log(message: str, *, error: bool = False) -> None:
    stream = sys.stderr if error else sys.stdout
    if stream is not None:
        print(message, file=stream)
        return
    report = os.environ.get("SPELLING_BEE_SELF_TEST_LOG")
    if report:
        with Path(report).open("a", encoding="utf-8") as log:
            log.write(message + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(argv) if argv is not None else sys.argv
    if "--self-test" in arguments[1:]:
        return self_test()
    configure_identity()
    app = QApplication(arguments)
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
