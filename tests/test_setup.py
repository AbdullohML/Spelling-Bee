"""Home, settings, and setup routes persist validated controller sessions."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRect, Signal, Qt
from PySide6.QtWidgets import QDialog, QMessageBox

from spelling_bee.audio import PIPER_VOICE, Speaker
from spelling_bee.controller import SessionController
from spelling_bee.models import Config, Player
from spelling_bee.storage import Store
from spelling_bee.ui.home import HomeWindow
from spelling_bee.ui.screens import display_options
from spelling_bee.ui.settings import SettingsDialog
from spelling_bee.ui.setup import SetupDialog
from spelling_bee.words import WordDraft


class FakeSpeaker(QObject):
    error = Signal(str)
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.engine = None
        self.voice = "Auto"
        self.plays = []
        self.stops = 0

    def voices(self):
        return ()

    def neural_voices(self):
        return ()

    @property
    def selected_voice(self):
        return self.voice

    def set_voice(self, name):
        if name != "Auto":
            return False
        self.voice = name
        return True

    def play(self, text, wav_path=None, rate=0.0):
        self.plays.append((text, wav_path, rate))

    def stop(self):
        self.stops += 1


class FakeLocale:
    def __init__(self, name):
        self._name = name

    def name(self):
        return self._name


class FakeVoice:
    def __init__(self, name, locale):
        self._name = name
        self._locale = FakeLocale(locale)

    def name(self):
        return self._name

    def locale(self):
        return self._locale


class FakeSpeechEngine(QObject):
    errorOccurred = Signal(object, str)
    stateChanged = Signal(object)

    def __init__(self, voices):
        super().__init__()
        self._voices = voices
        self._voice = voices[0]

    def availableVoices(self):
        return self._voices

    def voice(self):
        return self._voice

    def setVoice(self, voice):
        self._voice = voice

    def stop(self):
        pass

    def setRate(self, _rate):
        pass

    def setVolume(self, _volume):
        pass

    def say(self, _text):
        pass


class ReverseShuffle:
    def shuffle(self, values):
        values.reverse()


class FakeScreen:
    def __init__(self, name: str, x: int, y: int, width: int, height: int):
        self._name = name
        self._geometry = QRect(x, y, width, height)

    def name(self):
        return self._name

    def geometry(self):
        return self._geometry


def seed_store(root: Path) -> Store:
    store = Store(root)
    words = (
        ("apple", 1), ("banana", 1), ("cherry", 1),
        ("forest", 2), ("journey", 2), ("careful", 2),
        ("atmosphere", 3), ("brilliant", 3), ("curious", 3),
    )
    store.initialize(tuple(WordDraft(word, level, "A clue about a common thing",
                                      "понятие", "На уроке дети обсуждали понятие.")
                           for word, level in words))
    return store


def controller_for(store: Store, speaker: FakeSpeaker) -> SessionController:
    return SessionController(store, speaker, ReverseShuffle())


def test_display_choices_include_name_resolution_and_position(qtbot):
    options = display_options((FakeScreen("Projector", 1920, 0, 1920, 1080),))
    assert len(options) == 1
    assert options[0].label == "Projector — 1920 × 1080"
    assert options[0].key == "Projector|1920,0|1920x1080"


def test_settings_defaults_voice_preview_rate_display_and_cancel(qtbot, tmp_path):
    store = seed_store(tmp_path)
    speaker = FakeSpeaker()
    screens = (FakeScreen("Laptop", 0, 0, 1440, 900),)
    dialog = SettingsDialog(store, speaker, screens=screens)
    qtbot.addWidget(dialog)
    assert dialog.voice.currentData() == "Auto"
    assert dialog.rate.value() == 0
    assert dialog.display.currentData() is None
    assert not dialog.fullscreen.isChecked()
    dialog.rate.setValue(15)
    dialog.display.setCurrentIndex(dialog.display.findData(display_options(screens)[0].key))
    dialog.fullscreen.setChecked(True)
    qtbot.mouseClick(dialog.test_voice, Qt.MouseButton.LeftButton)
    assert speaker.plays == [("Spelling Bee", None, 0.15)]
    dialog._save()
    assert store.load_settings() == {
        "voice": "Auto", "rate": 0.15,
        "preferred_display": display_options(screens)[0].key, "fullscreen": True,
    }

    cancel = SettingsDialog(store, speaker, screens=())
    qtbot.addWidget(cancel)
    assert "unavailable" in cancel.status.text()
    cancel.rate.setValue(-20)
    cancel.reject()
    assert store.load_settings()["rate"] == 0.15
    store.close()


def test_setup_and_settings_fall_back_when_saved_display_is_missing(qtbot, tmp_path):
    store = seed_store(tmp_path)
    store.save_settings({"preferred_display": "Removed|100,0|1920x1080"})
    speaker = FakeSpeaker()
    setup = SetupDialog(store, controller_for(store, speaker), screens=())
    qtbot.addWidget(setup)
    assert setup.display.currentData() is None
    assert "unavailable" in setup.status.text()
    settings = SettingsDialog(store, speaker, screens=())
    qtbot.addWidget(settings)
    assert settings.display.currentData() is None
    assert "unavailable" in settings.status.text()
    store.close()


def test_settings_lists_only_local_english_voices_and_persists_selection(qtbot, tmp_path):
    store = seed_store(tmp_path)
    english = FakeVoice("Local English", "en_US")
    engine = FakeSpeechEngine((english, FakeVoice("French", "fr_FR")))
    speaker = Speaker(data_root=tmp_path, engine=engine, use_native=False)
    dialog = SettingsDialog(store, speaker, screens=())
    qtbot.addWidget(dialog)
    assert dialog.voice.count() == 2
    dialog.voice.setCurrentIndex(dialog.voice.findData("Local English"))
    dialog._save()
    assert engine.voice().name() == "Local English"
    assert store.load_settings()["voice"] == "Local English"
    speaker.stop()
    store.close()


def test_settings_previews_and_saves_neural_voice(qtbot, tmp_path):
    store = seed_store(tmp_path)
    piper = tmp_path / "piper"
    model = tmp_path / "voice.onnx"
    for file in (piper, model, Path(str(model) + ".json")):
        file.touch()
    speaker = Speaker(data_root=tmp_path, use_native=False, piper=piper, piper_model=model)
    played = []
    speaker.play = lambda text, **kwargs: played.append((text, kwargs))
    dialog = SettingsDialog(store, speaker, screens=())
    qtbot.addWidget(dialog)
    dialog.voice.setCurrentIndex(dialog.voice.findData(PIPER_VOICE))
    dialog.rate.setValue(15)
    dialog._test_voice()
    assert speaker.selected_voice == PIPER_VOICE
    assert played == [("Spelling Bee", {"rate": 0.15})]
    dialog._save()
    assert store.load_settings()["voice"] == PIPER_VOICE
    speaker.stop()
    store.close()


def test_setup_preserves_entries_validates_duplicate_names_and_shortage(qtbot, tmp_path):
    store = seed_store(tmp_path)
    speaker = FakeSpeaker()
    controller = controller_for(store, speaker)
    dialog = SetupDialog(store, controller, screens=())
    qtbot.addWidget(dialog)
    assert dialog.start_button.isEnabled()
    dialog.roster_fields[0].setText("Asha")
    dialog.roster_fields[1].setText("Mila")
    dialog.competitor_count.setValue(3)
    assert [field.text() for field in dialog.roster_fields] == ["Asha", "Mila", "Competitor 3"]
    dialog.roster_fields[2].setText("asha")
    assert not dialog.start_button.isEnabled()
    assert "unique" in dialog.name_error.text()
    dialog.roster_fields[2].setText("Noah")
    dialog.round_count.setValue(4)
    assert len(dialog.level_combos) == 4
    assert [combo.currentData() for combo in dialog.level_combos[:3]] == [1, 2, 3]
    assert "need 6" in dialog.availability.text()
    assert "more Easy" in dialog.level_error.text()
    assert not dialog.start_button.isEnabled()
    store.close()


def test_setup_uses_saved_display_and_starts_exactly_one_committed_session(qtbot, tmp_path):
    store = seed_store(tmp_path)
    speaker = FakeSpeaker()
    controller = controller_for(store, speaker)
    screens = (FakeScreen("Room", 0, 0, 1600, 900),)
    key = display_options(screens)[0].key
    store.save_settings({"preferred_display": key, "fullscreen": True})
    dialog = SetupDialog(store, controller, screens=screens)
    qtbot.addWidget(dialog)
    assert dialog.display.currentData() == key
    assert dialog.fullscreen.isChecked()
    assert [field.text() for field in dialog.roster_fields] == ["Competitor 1", "Competitor 2"]
    assert [combo.currentData() for combo in dialog.level_combos] == [1, 2, 3]
    observed = []
    dialog.sessionStarted.connect(observed.append)
    with qtbot.waitSignal(dialog.sessionStarted, timeout=1000):
        qtbot.mouseClick(dialog.start_button, Qt.MouseButton.LeftButton)
    saved = store.load_open()
    assert observed == [controller]
    assert saved is not None and saved.revision == 1
    assert saved.session.config.players == (Player(1, "Competitor 1"), Player(2, "Competitor 2"))
    assert saved.session.config.round_levels == (1, 2, 3)
    assert store.load_settings()["preferred_display"] == key
    assert store.load_settings()["fullscreen"] is True
    dialog._start()  # a repeated Start must not create another open session
    assert store.load_open().revision == 1
    store.close()


def test_home_routes_admin_settings_start_resume_and_confirmed_discard(qtbot, tmp_path, monkeypatch):
    store = seed_store(tmp_path)
    speaker = FakeSpeaker()
    controller = controller_for(store, speaker)
    home = HomeWindow(store, controller, speaker, tmp_path, screens=())
    qtbot.addWidget(home)
    home.show()

    with qtbot.waitSignal(home.administrationClosed, timeout=1000):
        qtbot.mouseClick(home.words_button, Qt.MouseButton.LeftButton)
        assert home._admin is not None and home._admin.isVisible()
        home._admin.close()
    assert home.isVisible()

    opened_settings = []
    monkeypatch.setattr(SettingsDialog, "exec", lambda dialog: opened_settings.append(dialog) or QDialog.DialogCode.Rejected)
    qtbot.mouseClick(home.settings_button, Qt.MouseButton.LeftButton)
    assert len(opened_settings) == 1

    def start_dialog(dialog):
        dialog._start()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(SetupDialog, "exec", start_dialog)
    with qtbot.waitSignal(home.sessionReady, timeout=1000) as started:
        qtbot.mouseClick(home.start_button, Qt.MouseButton.LeftButton)
    assert started.args == [controller]
    assert store.load_open() is not None
    assert not home.start_button.isEnabled()
    assert home.resume_button.text() == "Continue competition"

    with qtbot.waitSignal(home.sessionReady, timeout=1000):
        qtbot.mouseClick(home.resume_button, Qt.MouseButton.LeftButton)

    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    qtbot.mouseClick(home.discard_button, Qt.MouseButton.LeftButton)
    assert store.load_open() is not None
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    qtbot.mouseClick(home.discard_button, Qt.MouseButton.LeftButton)
    assert store.load_open() is None
    assert home.start_button.isEnabled()
    qtbot.mouseClick(home.exit_button, Qt.MouseButton.LeftButton)
    assert not home.isVisible()
    store.close()


def test_home_resume_and_discard_saved_session_before_controller_is_active(qtbot, tmp_path, monkeypatch):
    store = seed_store(tmp_path)
    writer = controller_for(store, FakeSpeaker())
    assert writer.start(Config((Player(1, "A"), Player(2, "B")), (1,)))
    reader = controller_for(store, FakeSpeaker())
    home = HomeWindow(store, reader, reader.speaker, tmp_path, screens=())
    qtbot.addWidget(home)
    home.show()
    assert home.recovery.isVisible()
    assert "Round 1 of 1" in home.recovery_details.text()
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    qtbot.mouseClick(home.discard_button, Qt.MouseButton.LeftButton)
    assert store.load_open() is not None
    with qtbot.waitSignal(home.sessionReady, timeout=1000):
        qtbot.mouseClick(home.resume_button, Qt.MouseButton.LeftButton)
    assert reader.status.value == "playing"
    assert store.load_open().session.revealed == frozenset()
    home.close()
    store.close()


def test_home_discard_can_remove_saved_session_without_resuming(qtbot, tmp_path, monkeypatch):
    store = seed_store(tmp_path)
    writer = controller_for(store, FakeSpeaker())
    assert writer.start(Config((Player(1, "A"), Player(2, "B")), (1,)))
    reader = controller_for(store, FakeSpeaker())
    home = HomeWindow(store, reader, reader.speaker, tmp_path, screens=())
    qtbot.addWidget(home)
    home.show()
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    qtbot.mouseClick(home.discard_button, Qt.MouseButton.LeftButton)
    assert store.load_open() is None
    assert reader.status is None
    home.close()
    store.close()
