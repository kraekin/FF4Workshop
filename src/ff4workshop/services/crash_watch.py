"""Notices when the whole program ends by itself, such as after an error in Qt.

Nothing of the editor runs any more then. Only Python can still write a few lines to a file that
is open already. They hold the folders of the editor, so they are never shown: the next start
makes a report from them and deletes them.
"""

import faulthandler
from pathlib import Path
from typing import BinaryIO

from ff4workshop.services.crash_report import of_sudden_end

_FILES = "running-*.tmp"
_MOST_FILES = 1000
_MOST_BYTES = 1_000_000


class CrashWatch:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._file: Path | None = None
        self._stream: BinaryIO | None = None

    def start(self) -> None:
        """Watch from now on. If the folder cannot be used, the editor works without it."""
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            for number in range(1, _MOST_FILES):
                file = self._folder / _FILES.replace("*", str(number))
                try:
                    self._stream = file.open("xb", buffering=0)
                except FileExistsError:
                    continue
                self._file = file
                faulthandler.enable(self._stream, all_threads=False)
                return
        except OSError:
            self.stop()

    def stop(self) -> None:
        """The program ends as it should."""
        if self._stream is None:
            return
        faulthandler.disable()
        self._stream.close()
        self._stream = None
        try:
            self._file.unlink(missing_ok=True)
        except OSError:
            pass  # The next start tries again.

    def reports(self) -> list[str]:
        """What happened to programs that ended by themselves. Their files are deleted."""
        found = []
        for file in sorted(self._folder.glob(_FILES)):
            try:
                with file.open("rb") as stream:
                    raw = stream.read(_MOST_BYTES).decode("utf-8", "replace")
                file.unlink()
            except OSError:
                continue  # Another window of the editor is still open.
            if report := of_sudden_end(raw):
                found.append(report)
        return found
