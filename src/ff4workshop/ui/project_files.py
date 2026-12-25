"""Choosing, saving and exporting files, for the main window."""

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from ff4workshop.errors import WorkshopError
from ff4workshop.project.document import SUFFIX
from ff4workshop.services.export import export_patch, export_rom
from ff4workshop.ui.autosave import offer
from ff4workshop.ui.export_question import may_export
from ff4workshop.ui.fields import finish_typing
from ff4workshop.ui.room import make_room

_ROM_FILES = "SNES ROM (*.sfc *.smc);;All files (*)"
_PROJECT_FILES = f"FF4Workshop project (*{SUFFIX})"


class ProjectFiles:
    """A part of MainWindow. It uses the window's session, state and view."""

    def open_last(self) -> None:
        if offer(self, self._go_on):
            return
        last = self.state.value("last", "", str)
        if last and Path(last).is_file():
            self.open_path(Path(last))

    def _go_on(self, session) -> bool:
        """Work on a project that was brought back. True if there is a new copy of it."""
        self.show_session(session)
        return self.autosave.save()

    def choose_rom(self) -> None:
        if self._may_close():
            name, _ = QFileDialog.getOpenFileName(self, "Choose ROM", self._folder(), _ROM_FILES)
            if name:
                self.open_path(Path(name))

    def choose_project(self) -> None:
        if self._may_close():
            name, _ = QFileDialog.getOpenFileName(
                self, "Open project", self._folder(), _PROJECT_FILES
            )
            if name:
                self.open_path(Path(name))

    def save(self) -> bool:
        finish_typing()
        if self.session.project.path is None:
            return self.save_as()
        return self._try("The project could not be saved.", self.session.save)

    def save_as(self) -> bool:
        finish_typing()
        name = self._ask_save("Save project", "", _PROJECT_FILES, SUFFIX)
        if not name:
            return False
        project = self.session.project
        before, project.name = project.name, name.stem
        done = self._try("The project could not be saved.", lambda: self.session.save(name))
        if done:
            self.state.set_value("last", str(name))
        else:
            project.name = before
        return done

    def export_as_rom(self) -> None:
        self._export("Export ROM", " (edited)", "SNES ROM (*.sfc)", ".sfc", export_rom)

    def export_as_patch(self) -> None:
        self._export("Export patch", "", "BPS patch (*.bps)", ".bps", export_patch)

    def _export(self, title: str, extra: str, files: str, suffix: str, work) -> None:
        finish_typing()
        # First, because the larger ROM can also solve what the checks would find.
        if not make_room(self, self.session):
            return
        self._update()
        if not may_export(self, self.view.checks, self.view.maps):
            return
        name = self._ask_save(title, extra, files, suffix)
        if name and self._try("Export failed.", lambda: work(self.session, name)):
            self.statusBar().showMessage(f"Exported {name.name}", 5000)

    def _ask_save(self, title: str, extra: str, files: str, suffix: str) -> Path | None:
        suggested = Path(self._folder()) / f"{self.session.project.name}{extra}{suffix}"
        name, _ = QFileDialog.getSaveFileName(self, title, str(suggested), files)
        if not name:
            return None
        path = Path(name)
        return path if path.suffix.lower() == suffix else path.with_name(path.name + suffix)

    def _folder(self) -> str:
        last = self.state.value("last", "", str)
        return str(Path(last).parent) if last else str(Path.home())

    def _try(self, problem: str, work) -> bool:
        try:
            work()
        except (WorkshopError, OSError) as error:
            self._problem(problem, error)
            return False
        self.view.canvas.setFocus()
        self.autosave.save()
        self._update()
        return True

    def _problem(self, summary: str, error: Exception) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", summary, parent=self)
        box.setInformativeText(str(error))
        box.exec()

    def _may_close(self) -> bool:
        finish_typing()
        if not self.session or not self.session.is_dirty:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            "FF4Workshop",
            f"Save the changes to {self.session.project.name}?",
            buttons.Save | buttons.Discard | buttons.Cancel,
        )
        return self.save() if answer == buttons.Save else answer == buttons.Discard
