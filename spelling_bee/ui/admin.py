"""Teacher word catalog, editor, CSV preview, and audio controls."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..audio import Speaker, resolve_override, store_override, valid_pcm_wave
from ..csv_io import ImportReport, read_csv, write_csv
from ..storage import Level, StorageError, Store
from ..words import WordDraft, WordValidationError, normalize


class _CsvReadWorker(QThread):
    ready = Signal(object, object)
    failed = Signal(str)

    def __init__(self, data_root: Path, filename: Path):
        super().__init__()
        self.data_root = Path(data_root)
        self.filename = Path(filename)

    def run(self) -> None:
        try:
            with Store(self.data_root) as store:
                store.initialize()
                existing = {normalize(word.english) for word in store.list_words()}
                self.ready.emit(read_csv(self.filename, store.level_names(), existing), store.list_levels())
        except Exception as exc:
            self.failed.emit(str(exc))


class _CsvWriteWorker(QThread):
    completed = Signal(int)
    failed = Signal(str)

    def __init__(self, data_root: Path, drafts: tuple[WordDraft, ...]):
        super().__init__()
        self.data_root = Path(data_root)
        self.drafts = drafts

    def run(self) -> None:
        try:
            with Store(self.data_root) as store:
                store.initialize()
                inserted = store.insert_batch(self.drafts)
            self.completed.emit(len(inserted))
        except Exception as exc:
            self.failed.emit(str(exc))


class WordEditorDialog(QDialog):
    """Validated word editor also reusable for adding a shortage refill."""

    def __init__(self, store: Store, data_root: Path, speaker: Speaker,
                 word_id: int | None = None, fixed_level_id: int | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.data_root = Path(data_root)
        self.speaker = speaker
        self.word_id = word_id
        self.fixed_level_id = fixed_level_id
        self._audio_key: str | None = None
        self._audio_source: Path | None = None
        self._levels = store.list_levels()
        self.setWindowTitle("Edit word" if word_id is not None else "Add word")
        self.setMinimumWidth(560)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.english = QLineEdit()
        self.english.setObjectName("wordEnglish")
        self.level = QComboBox()
        self.level.setObjectName("wordLevel")
        for level in self._levels:
            self.level.addItem(level.name, level.id)
        self.definition = QPlainTextEdit()
        self.definition.setObjectName("wordDefinition")
        self.translation = QPlainTextEdit()
        self.translation.setObjectName("wordTranslation")
        self.example = QPlainTextEdit()
        self.example.setObjectName("wordExample")
        self.definition.setMaximumHeight(76)
        self.translation.setMaximumHeight(76)
        self.example.setMaximumHeight(76)
        form.addRow("English word", self.english)
        form.addRow("Difficulty", self.level)
        form.addRow("English definition", self.definition)
        form.addRow("Russian translation", self.translation)
        form.addRow("Russian example", self.example)
        layout.addLayout(form)

        self.errors: dict[str, QLabel] = {}
        for field in ("english", "difficulty", "definition_en", "translation_ru", "example_ru"):
            error = QLabel()
            error.setObjectName(f"error_{field}")
            error.setStyleSheet("color: #a32222")
            error.setWordWrap(True)
            self.errors[field] = error
            layout.addWidget(error)

        audio_row = QHBoxLayout()
        self.audio_label = QLabel("No WAV attached")
        self.audio_label.setObjectName("wordAudioStatus")
        self.choose_audio = QPushButton("Choose WAV…")
        self.choose_audio.setObjectName("chooseWordAudio")
        self.remove_audio = QPushButton("Remove WAV")
        self.remove_audio.setObjectName("removeWordAudio")
        self.preview_audio = QPushButton("Preview")
        self.preview_audio.setObjectName("previewWordAudio")
        audio_row.addWidget(self.audio_label, 1)
        audio_row.addWidget(self.choose_audio)
        audio_row.addWidget(self.remove_audio)
        audio_row.addWidget(self.preview_audio)
        layout.addLayout(audio_row)
        self.status = QLabel()
        self.status.setObjectName("wordEditorStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("saveWord")
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.choose_audio.clicked.connect(self._choose_audio)
        self.remove_audio.clicked.connect(self._remove_audio)
        self.preview_audio.clicked.connect(self._preview)
        self.speaker.error.connect(self._speaker_error)

        if fixed_level_id is not None:
            self.level.setCurrentIndex(max(0, self.level.findData(fixed_level_id)))
            self.level.setEnabled(False)
        if word_id is not None:
            word = store.get_word(word_id)
            if word is None:
                raise StorageError("Word no longer exists")
            self.english.setText(word.english)
            self.level.setCurrentIndex(self.level.findData(word.level_id))
            self.definition.setPlainText(word.definition_en)
            self.translation.setPlainText(word.translation_ru)
            self.example.setPlainText(word.example_ru)
            self._audio_key = word.audio_key
            self._update_audio_label()

    def _update_audio_label(self) -> None:
        if self._audio_source is not None:
            name = self._audio_source.name
        elif self._audio_key:
            name = Path(self._audio_key).name
        else:
            name = "No WAV attached"
        self.audio_label.setText(name)

    def _choose_audio(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Choose pronunciation WAV", "", "WAV audio (*.wav)")
        if not filename:
            return
        source = Path(filename)
        if not valid_pcm_wave(source):
            self.status.setText("Choose a PCM WAV recording no longer than 30 seconds.")
            return
        self._audio_source = source
        self._update_audio_label()
        self.status.clear()

    def _remove_audio(self) -> None:
        self._audio_key = None
        self._audio_source = None
        self._update_audio_label()

    def _preview(self) -> None:
        try:
            wav_path = self._audio_source or resolve_override(self.data_root, self._audio_key)
            self.speaker.play(self.english.text(), wav_path)
        except ValueError as exc:
            self.status.setText(str(exc))

    def _speaker_error(self, message: str) -> None:
        self.status.setText(message)

    def _clear_errors(self) -> None:
        for label in self.errors.values():
            label.clear()

    def _save(self) -> None:
        self._clear_errors()
        audio_key = self._audio_key
        created_audio_key: str | None = None
        try:
            if self._audio_source is not None:
                audio_key = store_override(self._audio_source, self.data_root)
                created_audio_key = audio_key
            fields = {
                "english": self.english.text(),
                "level_id": self.level.currentData(),
                "definition_en": self.definition.toPlainText(),
                "translation_ru": self.translation.toPlainText(),
                "example_ru": self.example.toPlainText(),
                "audio_key": audio_key,
            }
            self.saved_word = self.store.save_word(fields, self.word_id)
        except WordValidationError as exc:
            if created_audio_key:
                (self.data_root / created_audio_key).unlink(missing_ok=True)
            self.errors.get(exc.field, self.errors["english"]).setText(str(exc))
            return
        except (StorageError, ValueError, OSError) as exc:
            if created_audio_key:
                (self.data_root / created_audio_key).unlink(missing_ok=True)
            self.status.setText(str(exc))
            return
        self.accept()


class ImportPreviewDialog(QDialog):
    """Preview imported rows and keep invalid batches non-importable."""

    def __init__(self, report: ImportReport, levels: tuple[Level, ...], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Preview CSV import")
        self.resize(760, 460)
        layout = QVBoxLayout(self)
        if report.valid:
            layout.addWidget(QLabel(f"{len(report.drafts)} words are valid and ready to import."))
        else:
            layout.addWidget(QLabel(f"Found {len(report.errors)} error(s). Fix every row before importing."))
        self.table = QTableWidget(len(report.drafts), 5)
        self.table.setObjectName("csvPreviewTable")
        self.table.setHorizontalHeaderLabels(("English", "Difficulty", "Definition", "Translation", "Example"))
        names = {level.id: level.name for level in levels}
        for row, draft in enumerate(report.drafts):
            values = (draft.english, names[draft.level_id], draft.definition_en, draft.translation_ru, draft.example_ru)
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        self.error_list = QPlainTextEdit()
        self.error_list.setObjectName("csvImportErrors")
        self.error_list.setReadOnly(True)
        self.error_list.setVisible(not report.valid)
        self.error_list.setPlainText("\n".join(f"Line {error.line}, {error.field}: {error.message}" for error in report.errors))
        layout.addWidget(self.error_list)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.import_button = buttons.addButton("Import", QDialogButtonBox.ButtonRole.AcceptRole)
        self.import_button.setObjectName("confirmCsvImport")
        self.import_button.setEnabled(report.valid and bool(report.drafts))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class AdminWindow(QMainWindow):
    """Searchable local word catalog and teacher editing actions."""

    csvPreviewed = Signal(bool)
    csvImportCompleted = Signal(int)

    def __init__(self, store: Store, data_root: Path, speaker: Speaker | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.data_root = Path(data_root)
        self.speaker = speaker or Speaker(data_root=self.data_root)
        self.setWindowTitle("Spelling Bee — Word administration")
        self.resize(980, 620)
        root = QWidget(self)
        layout = QVBoxLayout(root)
        self.setCentralWidget(root)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setObjectName("wordSearch")
        self.search.setPlaceholderText("Search words and hints")
        filters.addWidget(self.search, 1)
        self.level_filter = QComboBox()
        self.level_filter.setObjectName("wordLevelFilter")
        self.level_filter.addItem("All levels", None)
        for level in store.list_levels():
            self.level_filter.addItem(level.name, level.id)
        filters.addWidget(self.level_filter)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName("wordTable")
        self.table.setHorizontalHeaderLabels(("English", "Difficulty", "Definition", "Translation", "Example"))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSortingEnabled(False)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.action_buttons: dict[str, QPushButton] = {}
        for key, label in (("add", "Add"), ("edit", "Edit"), ("delete", "Delete"),
                           ("import", "Import CSV…"), ("export", "Export CSV…")):
            button = QPushButton(label)
            button.setObjectName(f"{key}Word" if key in ("add", "edit", "delete") else f"{key}Words")
            button.setMinimumHeight(40)
            actions.addWidget(button)
            self.action_buttons[key] = button
        layout.addLayout(actions)
        self.status = QLabel()
        self.status.setObjectName("adminStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self._csv_worker: QThread | None = None
        self.search.textChanged.connect(self.refresh)
        self.level_filter.currentIndexChanged.connect(self.refresh)
        self.table.itemDoubleClicked.connect(lambda _item: self.edit_word())
        self.action_buttons["add"].clicked.connect(self.add_word)
        self.action_buttons["edit"].clicked.connect(self.edit_word)
        self.action_buttons["delete"].clicked.connect(self.delete_word)
        self.action_buttons["import"].clicked.connect(self.import_words)
        self.action_buttons["export"].clicked.connect(self.export_words)
        self.refresh()

    def refresh(self, *_args: object) -> None:
        level_id = self.level_filter.currentData()
        words = self.store.list_words(self.search.text(), level_id)
        names = {level.id: level.name for level in self.store.list_levels()}
        self.table.setRowCount(len(words))
        for row, word in enumerate(words):
            values = (word.english, names[word.level_id], word.definition_en, word.translation_ru, word.example_ru)
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, word.id)
                self.table.setItem(row, column, cell)
        if words:
            self.table.resizeColumnsToContents()

    def _selected_word_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return int(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None

    def _editor(self, word_id: int | None = None, fixed_level_id: int | None = None) -> None:
        try:
            dialog = WordEditorDialog(self.store, self.data_root, self.speaker, word_id,
                                      fixed_level_id=fixed_level_id, parent=self)
        except StorageError as exc:
            self.status.setText(str(exc))
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.status.setText(f"Saved {dialog.saved_word.english}.")
            self.refresh()

    def add_word(self, *, level_id: int | None = None) -> None:
        self._editor(fixed_level_id=level_id)

    def edit_word(self) -> None:
        word_id = self._selected_word_id()
        if word_id is None:
            self.status.setText("Select a word to edit.")
            return
        self._editor(word_id)

    def delete_word(self) -> None:
        word_id = self._selected_word_id()
        word = self.store.get_word(word_id) if word_id is not None else None
        if word is None:
            self.status.setText("Select a word to delete.")
            return
        result = QMessageBox.question(self, "Delete word", f"Delete ‘{word.english}’ from the catalog?",
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if result != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.delete_word(word.id)
        except StorageError as exc:
            self.status.setText(str(exc))
            return
        self.status.setText(f"Deleted {word.english}.")
        self.refresh()

    def import_words(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Import words", "", "CSV files (*.csv)")
        if not filename:
            return
        self._set_import_busy(True)
        self.status.setText("Reading and validating CSV…")
        worker = _CsvReadWorker(self.store.data_root, Path(filename))
        self._csv_worker = worker
        worker.ready.connect(self._csv_preview)
        worker.failed.connect(self._csv_failed)
        worker.finished.connect(lambda current=worker: self._clear_csv_worker(current))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _csv_preview(self, report: ImportReport, levels: tuple[Level, ...]) -> None:
        self._set_import_busy(False)
        dialog = ImportPreviewDialog(report, levels, self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self.csvPreviewed.emit(report.valid and accepted)
        if not accepted:
            self.status.setText("CSV import cancelled.")
            return
        if not report.valid or not report.drafts:
            self.status.setText("CSV contains errors or no rows; no words imported.")
            return
        self._set_import_busy(True)
        self.status.setText("Importing words…")
        worker = _CsvWriteWorker(self.store.data_root, report.drafts)
        self._csv_worker = worker
        worker.completed.connect(self._csv_complete)
        worker.failed.connect(self._csv_failed)
        worker.finished.connect(lambda current=worker: self._clear_csv_worker(current))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _clear_csv_worker(self, worker: QThread) -> None:
        if self._csv_worker is worker:
            self._csv_worker = None

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._csv_worker is not None and self._csv_worker.isRunning():
            event.ignore()
            self.status.setText("Please wait for the CSV operation to finish before closing.")
            return
        super().closeEvent(event)

    def _set_import_busy(self, busy: bool) -> None:
        for button in self.action_buttons.values():
            button.setEnabled(not busy)
        self.search.setEnabled(not busy)
        self.level_filter.setEnabled(not busy)
        self.table.setEnabled(not busy)

    def _csv_complete(self, count: int) -> None:
        self._set_import_busy(False)
        self.status.setText(f"Imported {count} words.")
        self.refresh()
        self.csvImportCompleted.emit(count)

    def _csv_failed(self, message: str) -> None:
        self._set_import_busy(False)
        self.status.setText(f"CSV operation failed: {message}")

    def export_words(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(self, "Export words", "words.csv", "CSV files (*.csv)")
        if not filename:
            return
        destination = Path(filename)
        overwrite = destination.exists()
        if overwrite:
            result = QMessageBox.question(self, "Replace export file", f"Replace {destination.name}?",
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                          QMessageBox.StandardButton.No)
            if result != QMessageBox.StandardButton.Yes:
                return
        try:
            level_names = {level.id: level.name for level in self.store.list_levels()}
            write_csv(destination, self.store.list_words(), level_names, overwrite=overwrite)
        except (OSError, KeyError, ValueError) as exc:
            self.status.setText(f"Could not export CSV: {exc}")
            return
        self.status.setText(f"Exported {len(self.store.list_words())} words to {destination.name}.")
