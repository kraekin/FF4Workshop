"""Opens the text window, and keeps it and the main window up to date with each other."""

from collections.abc import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.texts import TextRef
from ff4workshop.services.text_uses import TextUses
from ff4workshop.services.texts import MAP_LINES, Texts
from ff4workshop.ui.map_view import MapView
from ff4workshop.ui.tester import Tester
from ff4workshop.ui.text_window import TextWindow


class TextTool(QObject):
    edited = Signal()

    def __init__(
        self, window: QWidget, view: MapView, tester: Tester,
        undo: Callable[[], None], redo: Callable[[], None],
    ) -> None:  # fmt: skip
        super().__init__(window)
        self._owner, self._view, self._tester = window, view, tester
        self._undo, self._redo = undo, redo
        self.window: TextWindow | None = None
        view.text_wanted.connect(self.open)
        view.edited.connect(self.refresh)

    @property
    def is_open(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self, ref: TextRef | None = None) -> None:
        """Show a text, or the lines of the map that is open."""
        if self.window is None:
            texts = Texts(self._view.maps)
            self.window = window = TextWindow(texts, TextUses(self._view.events), self._owner)
            window.edited.connect(self._edited)
            window.follow.connect(self._view.go_to)
            window.test_wanted.connect(self._test)
            window.undo_wanted.connect(self._undo)
            window.redo_wanted.connect(self._redo)
        elif not self.window.isVisible():
            self.window.refresh()
        if ref is None and not self.window.isVisible():
            number = self._view.scene.map.number
            if self._view.scene.map.world is None:
                ref = TextRef(MAP_LINES, number, 0)
        if ref is not None:
            self.window.show_text(ref)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _edited(self) -> None:
        self._view.texts_changed()
        self.edited.emit()

    def _test(self, ref: TextRef) -> None:
        self.window.finish_typing()
        self._tester.text(ref, self._view.scene.map.number)

    def refresh(self) -> None:
        if self.is_open:
            self.window.refresh()

    def show_place(self, place: object) -> bool:
        """After undo, show the text that changed. False if it was something else."""
        if not isinstance(place, TextRef):
            return False
        self._view.texts_changed()
        if self.is_open:
            self.window.refresh()
            self.window.show_text(place)
        return True

    def finish_typing(self) -> None:
        if self.window:
            self.window.finish_typing()

    def close(self) -> bool:
        """False if the user wants to correct a text first."""
        if self.window is None:
            return True
        if self.window.isVisible() and not self.window.close():
            return False
        self.window.deleteLater()
        self.window = None
        return True
