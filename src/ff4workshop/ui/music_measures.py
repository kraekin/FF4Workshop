"""The menu for measures: copying, inserting and removing them in all channels at once."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QInputDialog, QMenu, QPushButton

from ff4workshop.codecs.song import QUARTER
from ff4workshop.services.sound import measures
from ff4workshop.services.sound.changes import clock_text

if TYPE_CHECKING:
    from ff4workshop.ui.music_window import MusicWindow

_CHOOSE = "Drag along the numbers above the notes to choose measures"
_COPY_FIRST = "Copy measures first"
_MOST = 200


class MeasureTools(QObject):
    def __init__(self, window: MusicWindow, button: QPushButton) -> None:
        super().__init__(window)
        self._window = window
        self._copied: measures.Part | None = None
        self.menu = QMenu(button)
        self.menu.setToolTipsVisible(True)
        add = self.menu.addAction
        self.copy = add("Copy\tCtrl+C", window.roll.copy)
        self.paste = add("Paste over what is there\tCtrl+V", lambda: self._paste(move=False))
        self.paste_in = add("Insert what was copied", lambda: self._paste(move=True))
        self.menu.addSeparator()
        self.insert = add("Insert empty measures...", self._ask_insert)
        self.remove = add("Remove measures", self._remove)
        self.clear = add("Remove only the notes\tDel", lambda: self.run("clear"))
        button.setMenu(self.menu)
        self.menu.aboutToShow.connect(self._show)
        window.roll.measures_wanted.connect(self.run)

    def _show(self) -> None:
        chosen = self._window.roll.state.part is not None
        for action, on, why in (
            (self.copy, chosen, _CHOOSE), (self.remove, chosen, _CHOOSE),
            (self.clear, chosen, _CHOOSE), (self.paste, self._copied is not None, _COPY_FIRST),
            (self.paste_in, self._copied is not None, _COPY_FIRST),
        ):  # fmt: skip
            action.setEnabled(on)
            action.setToolTip("" if on else why)

    def run(self, what: str) -> None:
        """What the keys of the piano roll do with measures."""
        part = self._window.roll.state.part
        if what == "paste":
            self._paste(move=False)
        elif part and what == "copy":
            book, tune = self._window.book, self._window.page.tune
            self._copied = measures.copy(tune, book.instruments, *part) or self._copied
        elif part:
            self._write(lambda old: measures.clear(old, *part), "Remove notes")

    def _write(self, change, name: str) -> None:
        tune = self._window.page.tune
        self._window.do(lambda: tune.write(change(tune.channels), name))

    def _paste(self, *, move: bool) -> None:
        part, window = self._copied, self._window
        if part is None:
            return
        at, tune = window.roll.state.cursor, window.page.tune
        window.do(lambda: measures.paste(tune, window.book.instruments, part, at, move=move))
        window.roll.set_cursor(at + part.length)

    def _ask_insert(self) -> None:
        state = self._window.roll.state
        at, size = min(state.cursor, self._window.page.tune.length), QUARTER * state.beats
        text = f"How many? They go in at {clock_text(at, state.beats)}, where the mark is."
        count, ok = QInputDialog.getInt(
            self._window, "Insert empty measures", text, 1, 1, _MOST
        )  # fmt: skip
        if ok:
            self.insert_empty(at, count * size)

    def insert_empty(self, at: int, length: int) -> None:
        self._write(lambda old: measures.insert(old, at, length), "Insert measures")

    def _remove(self) -> None:
        part = self._window.roll.state.part
        self._write(lambda old: measures.remove(old, *part), "Remove measures")
        self._window.roll.set_part(None)
