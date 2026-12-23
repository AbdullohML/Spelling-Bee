"""Teacher administration widgets exercise the storage and CSV contracts."""

import wave
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from spelling_bee.audio import Speaker
from spelling_bee.csv_io import read_csv
from spelling_bee.seed import starter_words
from spelling_bee.storage import Store
from spelling_bee.ui import admin
from spelling_bee.ui.admin import AdminWindow, ImportPreviewDialog, WordEditorDialog


class RecordingSpeaker(QObject):
    error = Signal(str)

    def __init__(self):
        super().__init__()
        self.calls = []

    def play(self, text, wav_path=None, rate=0.0):
        self.calls.append((text, wav_path, rate))


def make_wave(path: Path) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\x00\x00" * 800)


@pytest.fixture
def catalog(tmp_path):
    store = Store(tmp_path)
    store.initialize(starter_words())
    speaker = Speaker(data_root=tmp_path, espeak=tmp_path / "missing-espeak", use_native=False)
    yield store, speaker
    speaker.stop()
    store.close()


def test_search_level_filter_add_edit_and_validation(qtbot, catalog, tmp_path):
    store, speaker = catalog
    window = AdminWindow(store, tmp_path, speaker)
    qtbot.addWidget(window)
    window.show()
    assert window.table.rowCount() == 92

    window.search.setText("Яблоко")
    assert window.table.rowCount() == 1
    window.search.clear()
    window.level_filter.setCurrentIndex(window.level_filter.findData(2))
    assert window.table.rowCount() == 30

    dialog = WordEditorDialog(store, tmp_path, speaker, parent=window)
    dialog.english.setText("puzzle")
    dialog.level.setCurrentIndex(dialog.level.findData(1))
    dialog.definition.setPlainText("A problem that needs thought to solve")
    dialog.translation.setPlainText("головоломка")
    dialog.example.setPlainText("Мы вместе решили головоломку.")
    dialog._save()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert store.list_words("puzz")[0].english == "puzzle"

    duplicate = WordEditorDialog(store, tmp_path, speaker, parent=window)
    duplicate.english.setText("PUZZLE")
    duplicate.level.setCurrentIndex(duplicate.level.findData(3))
    duplicate.definition.setPlainText("A problem that needs thought to solve")
    duplicate.translation.setPlainText("головоломка")
    duplicate.example.setPlainText("Мы решили эту головоломку.")
    duplicate._save()
    assert duplicate.result() != QDialog.DialogCode.Accepted
    assert "Duplicate" in duplicate.status.text()

    invalid = WordEditorDialog(store, tmp_path, speaker, parent=window)
    invalid.english.setText("apple")
    invalid.level.setCurrentIndex(invalid.level.findData(1))
    invalid.definition.setPlainText("An apple is a round fruit")
    invalid.translation.setPlainText("яблоко")
    invalid.example.setPlainText("Она положила яблоко в корзину.")
    invalid._save()
    assert invalid.result() != QDialog.DialogCode.Accepted
    assert invalid.errors["definition_en"].text()

    edited = store.list_words("puzzle")[0]
    editor = WordEditorDialog(store, tmp_path, speaker, edited.id, parent=window)
    editor.english.setText("riddle")
    editor.definition.setPlainText("A question or problem that is hard to answer")
    editor.translation.setPlainText("загадка")
    editor.example.setPlainText("Бабушка загадала нам трудную загадку.")
    editor._save()
    assert store.get_word(edited.id).english == "riddle"
    window.close()


def test_wav_attachment_and_remove_are_profile_local(qtbot, catalog, tmp_path, monkeypatch):
    store, _speaker = catalog
    speaker = RecordingSpeaker()
    source = tmp_path / "teacher.wav"
    make_wave(source)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(source), ""))
    dialog = WordEditorDialog(store, tmp_path, speaker)
    dialog.english.setText("puzzle")
    dialog.level.setCurrentIndex(dialog.level.findData(1))
    dialog.definition.setPlainText("A problem that needs thought to solve")
    dialog.translation.setPlainText("головоломка")
    dialog.example.setPlainText("Мы решили интересную головоломку.")
    qtbot.mouseClick(dialog.choose_audio, Qt.MouseButton.LeftButton)
    assert dialog.audio_label.text() == source.name
    dialog._preview()
    assert speaker.calls[-1] == ("puzzle", source, 0.0)
    dialog._save()
    word = store.list_words("puzzle")[0]
    assert word.audio_key and (tmp_path / word.audio_key).is_file()
    assert source.is_file()

    remove = WordEditorDialog(store, tmp_path, speaker, word.id)
    remove._remove_audio()
    remove._save()
    assert store.get_word(word.id).audio_key is None


def test_delete_requires_confirmation(qtbot, catalog, tmp_path, monkeypatch):
    store, speaker = catalog
    window = AdminWindow(store, tmp_path, speaker)
    qtbot.addWidget(window)
    window.show()
    window.table.selectRow(0)
    selected = window._selected_word_id()
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    window.delete_word()
    assert store.get_word(selected) is not None
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Yes)
    window.delete_word()
    assert store.get_word(selected) is None
    window.close()


def test_csv_preview_errors_prevent_import_and_round_trip(qtbot, catalog, tmp_path, monkeypatch):
    store, speaker = catalog
    window = AdminWindow(store, tmp_path, speaker)
    qtbot.addWidget(window)
    window.show()
    good = tmp_path / "import.csv"
    good.write_text("english,difficulty,definition_en,translation_ru,example_ru\n"
                    "puzzle,Easy,A problem that needs thought to solve,головоломка,Мы решили головоломку.\n",
                    encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(good), ""))
    monkeypatch.setattr(ImportPreviewDialog, "exec", lambda _self: QDialog.DialogCode.Accepted)
    before = len(store.list_words())
    with qtbot.waitSignal(window.csvImportCompleted, timeout=5000) as completion:
        window.import_words()
    assert completion.args == [1]
    assert len(store.list_words()) == before + 1
    assert store.list_words("puzz")[0].english == "puzzle"

    bad = tmp_path / "bad.csv"
    bad.write_text("english,difficulty,definition_en,translation_ru,example_ru\n"
                   "zebra,Easy,An animal,зебра,Зебра стоит у дерева.\n"
                   "apple,Easy,A fruit,яблоко,Яблоко лежит на столе.\n", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(bad), ""))
    before = len(store.list_words())
    with qtbot.waitSignal(window.csvPreviewed, timeout=5000) as preview:
        window.import_words()
    assert preview.args == [False]
    assert len(store.list_words()) == before
    report = read_csv(bad, store.level_names(), {word.english.casefold() for word in store.list_words()})
    dialog = ImportPreviewDialog(report, store.list_levels())
    assert not dialog.import_button.isEnabled()
    assert "Line 3" in dialog.error_list.toPlainText()

    export = tmp_path / "round-trip.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(export), ""))
    window.export_words()
    report = read_csv(export, store.level_names())
    assert report.valid
    expected = [(word.english, word.level_id, word.definition_en, word.translation_ru, word.example_ru)
                for word in store.list_words()]
    assert [(draft.english, draft.level_id, draft.definition_en, draft.translation_ru, draft.example_ru)
            for draft in report.drafts] == expected
    with Store(tmp_path / "round-trip-profile") as restored:
        restored.initialize()
        imported = restored.insert_batch(report.drafts)
        assert [(word.english, word.level_id, word.definition_en, word.translation_ru, word.example_ru)
                for word in imported] == [
                (word.english, word.level_id, word.definition_en, word.translation_ru, word.example_ru)
                for word in store.list_words()]
    window.close()


def test_export_existing_file_requires_yes(qtbot, catalog, tmp_path, monkeypatch):
    store, speaker = catalog
    window = AdminWindow(store, tmp_path, speaker)
    qtbot.addWidget(window)
    destination = tmp_path / "words.csv"
    destination.write_text("keep me", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(destination), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.No)
    window.export_words()
    assert destination.read_text(encoding="utf-8") == "keep me"
    window.close()
