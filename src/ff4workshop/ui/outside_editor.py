"""Lets another drawing program work on a picture, and notices each time it saves."""

import tempfile
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, QTimer

from ff4workshop.errors import WorkshopError

_WAIT = 400
"""Milliseconds. Programs write a file in several goes."""


class OutsideEditor(QObject):
    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._folder: tempfile.TemporaryDirectory | None = None
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._changed)
        self._watcher.directoryChanged.connect(self._changed)
        self._later = QTimer(self, singleShot=True, interval=_WAIT)
        self._later.timeout.connect(self._look)
        self._files: dict[Path, Callable[[Path], None]] = {}
        self._seen: dict[Path, bytes] = {}

    def file_for(self, name: str, *what: object) -> Path:
        """Where a picture goes while the other program has it. Several can have the same name,
        so what it is makes the folder."""
        if self._folder is None:
            self._folder = tempfile.TemporaryDirectory(
                prefix="FF4Workshop-", ignore_cleanup_errors=True
            )
        folder = Path(self._folder.name) / "-".join(map(str, what))
        folder.mkdir(exist_ok=True)
        self._watcher.addPath(str(folder))
        return folder / f"{name}.png"

    def start(self, program: str, path: Path) -> None:
        if not QProcess.startDetached(program, [str(path)])[0]:
            raise WorkshopError(f"{Path(program).name} could not be started")

    def watch(self, path: Path, saved: Callable[[Path], None]) -> None:
        """Call saved each time the file has other content. Call this after writing it."""
        self._files[path], self._seen[path] = saved, path.read_bytes()
        self._watcher.addPath(str(path))

    def _changed(self) -> None:
        self._later.start()

    def _look(self) -> None:
        for path, saved in list(self._files.items()):
            try:
                data = path.read_bytes()
            except OSError:
                continue  # The program is still writing, or is about to put a new file here.
            # Many programs replace the file, and then it has to be watched again.
            self._watcher.addPath(str(path))
            if data and data != self._seen[path]:
                self._seen[path] = data
                saved(path)

    def close(self) -> None:
        """Forget all files. What was saved so far is in the project."""
        self._later.stop()
        self._files.clear()
        self._seen.clear()
        if watched := [*self._watcher.files(), *self._watcher.directories()]:
            self._watcher.removePaths(watched)
        if self._folder is not None:
            self._folder.cleanup()
            self._folder = None
