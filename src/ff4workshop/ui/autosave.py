"""Saves the open project by itself, and offers it again if the program did not end as usual."""

from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QLockFile, QObject, QStandardPaths, QTimer
from PySide6.QtWidgets import QMessageBox, QWidget

from ff4workshop.errors import WorkshopError
from ff4workshop.project import autosave as content
from ff4workshop.project.document import SUFFIX
from ff4workshop.project.session import Session

_EVERY = 30_000


def folder() -> Path:
    place = QStandardPaths.StandardLocation.AppLocalDataLocation
    return Path(QStandardPaths.writableLocation(place)) / "autosave"


def _lock(file: Path) -> QLockFile:
    """Held while a program uses the file. Windows gives it up when the program is gone."""
    lock = QLockFile(str(file) + ".lock")
    lock.setStaleLockTime(0)
    return lock


class Autosave(QObject):
    def __init__(self, parent: QObject, tell: Callable[[str], None]) -> None:
        super().__init__(parent)
        self._tell = tell
        self._session: Session | None = None
        self._file: Path | None = None
        self._lock: QLockFile | None = None
        self._written: tuple | None = None
        self._failed = False
        self._timer = QTimer(self, interval=_EVERY)
        self._timer.timeout.connect(self.save)

    def watch(self, session: Session) -> None:
        """Look after another project. What was kept of the last one is not needed any more."""
        self.clear()
        self._session = session
        self._timer.start()

    def save(self) -> bool:
        """Keep the project as it is now, if it has changes that are not saved. True if it is."""
        session = self._session
        if session is None:
            return False
        if not session.is_dirty:
            self.clear()
            return True
        now = session.edits(), session.expanded
        if now == self._written:
            return True
        try:
            if self._file is None:
                self._start()
            content.write(session, self._file)
        except OSError as error:
            if not self._failed:
                self._tell(f"The project could not be saved automatically: {error.strerror}")
            self._failed = True
            return False
        self._written, self._failed = now, False
        return True

    def _start(self) -> None:
        folder().mkdir(parents=True, exist_ok=True)
        file = folder() / f"{uuid4().hex}{SUFFIX}"
        self._lock = _lock(file)
        self._lock.tryLock(0)
        self._file = file

    def clear(self) -> None:
        """Nothing has to be kept: it was saved, or the user does not want it."""
        try:
            if self._file:
                self._file.unlink(missing_ok=True)
        except OSError:
            return  # Tried again the next time.
        if self._lock:
            self._lock.unlock()
        self._file = self._lock = self._written = None

    def stop(self) -> None:
        self._timer.stop()
        self.clear()
        self._session = None


def offer(parent: QWidget, use: Callable[[Session], bool]) -> bool:
    """Ask about projects that were not saved. True if one of them is open now.

    The copy goes away once use says that the open project has another one.
    """
    for one in content.leftovers(folder()):
        lock = _lock(one.file)
        if not lock.tryLock(0):
            continue  # Another window of the program is working on it.
        try:
            answer = _ask(parent, one)
            if answer is None:
                return False
            if answer:
                try:
                    session = content.restore(one)
                except (WorkshopError, OSError) as error:
                    _failed(parent, error)
                    continue
                if use(session):
                    one.file.unlink(missing_ok=True)
                return True
            one.file.unlink(missing_ok=True)
        finally:
            lock.unlock()
    return False


def _failed(parent: QWidget, error: Exception) -> None:
    text = "The project could not be brought back."
    box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", text, parent=parent)
    box.setInformativeText(str(error))
    box.exec()


def _ask(parent: QWidget, one: content.Leftover) -> bool | None:
    """True to go on, False to throw it away, None to decide later."""
    roles = QMessageBox.ButtonRole
    box = QMessageBox(
        QMessageBox.Icon.Question,
        "FF4Workshop",
        f"{one.name} has changes that were not saved.",
        parent=parent,
    )
    box.setInformativeText(
        "FF4Workshop did not close as usual the last time. It kept a copy from "
        f"{one.time:%d %B %Y, %H:%M}.\n\nYour project file is not changed until you save."
    )
    go_on = box.addButton("Go on with it", roles.AcceptRole)
    later = box.addButton("Ask again later", roles.RejectRole)
    throw = box.addButton("Delete the copy", roles.DestructiveRole)
    box.setDefaultButton(go_on)
    box.setEscapeButton(later)
    for button in (go_on, later, throw):
        # The default button has bolder text, which the box does not plan for.
        button.setMinimumWidth(button.sizeHint().width() + 16)
    box.exec()
    clicked = box.clickedButton()
    return True if clicked is go_on else False if clicked is throw else None
