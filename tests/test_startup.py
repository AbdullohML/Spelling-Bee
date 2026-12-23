"""Bootstrap checks for package, Qt modules and path isolation."""

from pathlib import Path

from PySide6 import QtMultimedia, QtTextToSpeech, QtWidgets
from PySide6.QtCore import QCoreApplication

from spelling_bee import app


def test_required_qt_modules_import() -> None:
    assert QtWidgets.QApplication
    assert QtMultimedia.QSoundEffect
    assert QtTextToSpeech.QTextToSpeech


def test_window_open_and_close(qtbot) -> None:
    window = app.create_window()
    qtbot.addWidget(window)
    window.show()
    assert window.isVisible()
    assert window.windowTitle() == "Spelling Bee"
    window.close()
    assert not window.isVisible()


def test_data_and_resource_paths_are_distinct(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SPELLING_BEE_DATA_DIR", str(tmp_path / "profile"))
    app.configure_identity()
    assert QCoreApplication.applicationName() == app.APP_NAME
    assert app.data_root() == tmp_path / "profile"
    assert app.data_root(tmp_path / "other") == tmp_path / "other"
    assert not (tmp_path / "profile").exists()
    assert app.resource_path("words.csv").parent == Path(app.__file__).resolve().parent / "resources"


def test_self_test_switch_runs_before_starting_the_desktop(monkeypatch) -> None:
    monkeypatch.setattr(app, "self_test", lambda: 7)
    assert app.main(("SpellingBee", "--self-test")) == 7
