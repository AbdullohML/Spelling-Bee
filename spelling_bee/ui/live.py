"""Live session orchestration and display lifecycle."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import QMessageBox, QWidget

from ..audio import Speaker
from ..controller import SessionController
from ..models import Cancel, End, Finish, HideAll, Status, Undo
from ..storage import Store
from ..views import JudgeView, StudentView
from ..words import WordDraft
from .admin import WordEditorDialog
from .judge import JudgeWindow
from .results import ResultsWindow
from .screens import display_options
from .student import StudentWindow

class CloseChoice(Enum):
    SAVE = "save"
    END = "end"
    CANCEL = "cancel"
    BACK = "back"


class LiveCoordinator:
    """Own live widgets and connect only committed controller projections."""

    def __init__(self, home: QWidget, store: Store, speaker: Speaker, data_root: Path,
                 screens: Iterable[QScreen] | None = None):
        self.home = home
        self.store = store
        self.speaker = speaker
        self.data_root = Path(data_root)
        self.screen_objects = tuple(screens) if screens is not None else None
        self.controller: SessionController | None = None
        self._connected_controller: SessionController | None = None
        self.judge: JudgeWindow | None = None
        self.student: StudentWindow | None = None
        self.results: ResultsWindow | None = None
        self._student_closing = False
        self._student_screen: QScreen | None = None
        self._last_judge: JudgeView | None = None

    def _available_screens(self) -> tuple[QScreen, ...]:
        if self.screen_objects is not None:
            return self.screen_objects
        from PySide6.QtGui import QGuiApplication
        return tuple(QGuiApplication.screens())

    def _selected_screen(self) -> QScreen | None:
        screens = self._available_screens()
        settings = self.store.load_settings()
        key = settings["preferred_display"]
        options = display_options(screens)
        selected_index = next((index for index, option in enumerate(options) if option.key == key), None)
        if selected_index is not None:
            return screens[selected_index]
        from PySide6.QtGui import QGuiApplication
        primary = QGuiApplication.primaryScreen()
        return next((screen for screen in screens if screen is not primary), primary or (screens[0] if screens else None))

    def open(self, controller: SessionController) -> None:
        if self.judge is not None:
            self.judge.raise_()
            self.judge.activateWindow()
            return
        views = controller.current_views()
        if views is None:
            self.home.show()
            return
        self.controller = controller
        self._last_judge = views[0]
        levels = {level.id: level.name for level in self.store.list_levels()}
        self.judge = JudgeWindow(level_names=levels)
        self.student = StudentWindow()
        self.student.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.judge.actionRequested.connect(self._dispatch)
        self.judge.playRequested.connect(controller.play)
        self.judge.reopenRequested.connect(self.reopen_student)
        self.judge.closeRequested.connect(self._judge_close_requested)
        self.judge.addWordRequested.connect(self._add_word)
        self.judge.set_attached(True)
        self.judge.render(views[0], controller.revision or 0)
        self.judge.set_undo_available(controller.can_undo, controller.undo_target)
        self.student.render(views[1])
        self.student.displayLost.connect(self._student_lost)
        if self._connected_controller is not controller:
            controller.judgeChanged.connect(self._judge_changed)
            controller.studentChanged.connect(self._student_changed)
            controller.problem.connect(self._problem)
            controller.sessionClosed.connect(self._session_closed)
            self._connected_controller = controller
        self.home.hide()
        self._place_student(self.student)
        self.judge.show()
        self.student.show()
        self.judge.display_status.setText(
            "Verify the operating system uses extended, not mirrored, displays; keep this judge window private.")
        self._show_single_screen_notice()
        if views[0].status == Status.RESULTS:
            self._show_results(views[0])

    def _show_single_screen_notice(self) -> None:
        screens = self._available_screens()
        if len(screens) <= 1 and self.judge is not None and self.student is not None:
            self.judge.set_attached(True, "Single-screen rehearsal: the public and judge windows share this display. Check privacy before projecting.")
            screen = screens[0] if screens else None
            if screen is not None:
                width = screen.geometry().width()
                self.judge.setGeometry(screen.geometry().x(), screen.geometry().y(), width // 2, screen.geometry().height())
                self.student.setGeometry(screen.geometry().x() + width // 2, screen.geometry().y(), width - width // 2, screen.geometry().height())

    def _place_student(self, student: StudentWindow) -> None:
        screen = self._selected_screen()
        if screen is None:
            return
        student.winId()
        handle = student.windowHandle()
        if handle is not None:
            handle.setScreen(screen)
        self._student_screen = screen
        geometry = screen.geometry()
        if len(self._available_screens()) <= 1:
            student.setGeometry(geometry)
            return
        if self.store.load_settings()["fullscreen"]:
            student.setGeometry(geometry)
            student.showFullScreen()
        else:
            width = round(geometry.width() * 0.82)
            height = round(geometry.height() * 0.82)
            student.setGeometry(geometry.x() + (geometry.width() - width) // 2,
                                geometry.y() + (geometry.height() - height) // 2,
                                width, height)

    def _judge_changed(self, view: JudgeView) -> None:
        if self.judge is None or self.controller is None:
            return
        projections = self.controller.current_views()
        if projections is not None:
            view = projections[0]
            self._last_judge = view
            if self.student is not None:
                self.student.render(projections[1])
        self.judge.render(view, self.controller.revision or 0)
        self.judge.set_undo_available(self.controller.can_undo, self.controller.undo_target)
        if view.status == Status.RESULTS:
            self._show_results(view)
        elif self.results is not None:
            self.results.close()
            self.results = None
            self.judge.show()

    def _student_changed(self, view: StudentView) -> None:
        if self.student is not None:
            self.student.render(view)

    def _dispatch(self, action: object, revision: int) -> None:
        if self.controller is not None:
            self.controller.dispatch(action, revision)

    def _problem(self, message: str) -> None:
        if self.judge is not None:
            self.judge.report_problem(message)

    def _student_lost(self) -> None:
        if self._student_closing:
            return
        self.speaker.stop()
        if self.controller is not None and self.controller.status in (Status.PLAYING, Status.NEEDS_WORDS):
            revision = self.controller.revision
            if revision is not None:
                self.controller.dispatch(HideAll(), revision)
        self.student = None
        self._student_screen = None
        if self.judge is not None:
            self.judge.set_attached(False, "Student view closed. Live controls are locked until it is reopened.")
        if self.results is not None and self._last_judge is not None and self.controller is not None:
            self.results.render(self._last_judge, False, False)

    def reopen_student(self) -> None:
        if self.controller is None or self.judge is None:
            return
        if self.student is not None:
            self.student.raise_()
            return
        views = self.controller.current_views()
        if views is None:
            return
        self._last_judge = views[0]
        student = StudentWindow()
        student.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        student.render(views[1])
        student.displayLost.connect(self._student_lost)
        self.student = student
        self._place_student(student)
        student.show()
        self.judge.set_attached(True)
        self.judge.render(views[0], self.controller.revision or 0)
        self.judge.set_undo_available(self.controller.can_undo, self.controller.undo_target)
        self._show_single_screen_notice()
        if views[0].status == Status.RESULTS:
            self._show_results(views[0])

    def screen_removed(self, screen: QScreen) -> None:
        if self.student is not None and self._student_screen == screen:
            self.student.close()

    def _show_results(self, view: JudgeView) -> None:
        if self.judge is None or self.controller is None:
            return
        if self.results is None:
            self.results = ResultsWindow()
            self.results.undoRequested.connect(self._undo_results)
            self.results.finishRequested.connect(self._finish)
            self.results.reopenRequested.connect(self.reopen_student)
            self.results.closeRequested.connect(self._return_to_judge)
        self.results.render(view, self.controller.can_undo and self.student is not None, self.student is not None)
        self.judge.hide()
        self.results.show()
        self.results.raise_()

    def _undo_results(self) -> None:
        if self.controller is None or self.results is None or self.student is None or not self.controller.can_undo:
            return
        answer = QMessageBox.question(
            self.results, "Undo last decision",
            (f"Undo the last decision for {self.controller.undo_target[0]} in round "
             f"{self.controller.undo_target[1]} and restore their turn?" if self.controller.undo_target
             else "Undo the last decision and restore the previous turn?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes and self.controller.revision is not None:
            self.controller.dispatch(Undo(), self.controller.revision)

    def _return_to_judge(self) -> None:
        if self.results is not None:
            self.results.hide()
        if self.judge is not None:
            self.judge.show()
            self.judge.raise_()

    def _finish(self) -> None:
        if self.controller is not None and self.controller.revision is not None:
            self.controller.dispatch(Finish(), self.controller.revision)

    def _add_word(self) -> None:
        if self.controller is None or self.controller.status != Status.NEEDS_WORDS:
            return
        saved = self.store.load_open()
        if saved is None:
            return
        level_id = saved.session.config.round_levels[saved.session.turn.round_index]
        dialog = WordEditorDialog(self.store, self.data_root, self.speaker, fixed_level_id=level_id,
                                  parent=self.judge)
        if dialog.exec() == dialog.DialogCode.Accepted:
            fields = dialog.saved_word
            draft = WordDraft(fields.english, fields.level_id, fields.definition_en,
                              fields.translation_ru, fields.example_ru, fields.audio_key)
            self.controller.refill_word(draft, self.controller.revision or 0)

    def _ask_close(self) -> CloseChoice:
        box = QMessageBox(self.judge)
        box.setWindowTitle("Leave competition")
        box.setText("Choose what to do with this saved competition.")
        save = box.addButton("Save and exit", QMessageBox.ButtonRole.AcceptRole)
        end = box.addButton("End competition", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("Cancel competition", QMessageBox.ButtonRole.DestructiveRole)
        back = box.addButton("Back", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(back)
        box.exec()
        clicked = box.clickedButton()
        return CloseChoice.SAVE if clicked is save else CloseChoice.END if clicked is end else \
            CloseChoice.CANCEL if clicked is cancel else CloseChoice.BACK

    def _judge_close_requested(self) -> None:
        if self.controller is None or self.judge is None:
            return
        choice = self._ask_close()
        if choice == CloseChoice.BACK:
            return
        if choice == CloseChoice.END:
            if self.controller.revision is not None:
                self.controller.dispatch(End(), self.controller.revision)
            return
        if choice == CloseChoice.CANCEL:
            if self.controller.revision is not None:
                self.controller.dispatch(Cancel(), self.controller.revision)
            return
        if self.controller.status in (Status.PLAYING, Status.NEEDS_WORDS) and self.controller.revision is not None:
            self.controller.dispatch(HideAll(), self.controller.revision)
            self.speaker.stop()
        self._close_windows()
        self.home.show()
        self.home.raise_()

    def _close_windows(self) -> None:
        self._student_closing = True
        for window in (self.student, self.judge, self.results):
            if window is not None:
                if isinstance(window, (StudentWindow, JudgeWindow, ResultsWindow)):
                    window.allow_close()
                window.close()
        self.student = None
        self.judge = None
        self.results = None
        self._student_closing = False

    def _session_closed(self) -> None:
        self._close_windows()
        self.controller = None
        self.home.show()
        self.home.raise_()
        self.home.activateWindow()
