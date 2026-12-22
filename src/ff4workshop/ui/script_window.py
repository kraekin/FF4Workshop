"""The window that the script drawer can move to, together with the panel for its steps."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QDialog, QPushButton, QSplitter, QVBoxLayout, QWidget

from ff4workshop.ui.kit import XL, L, WindowState, set_margins


class ScriptWindow(QDialog):
    closed = Signal()

    def __init__(self, parent: QWidget, drawer: QWidget, panel: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Script")
        self._state = WindowState("script")
        self.split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        self.split.addWidget(drawer)
        self.split.addWidget(panel)
        self.split.setStretchFactor(0, 1)
        self.split.setSizes([620, 320])
        # Enter must not press anything.
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split)
        self.setMinimumSize(820, 420)
        self.resize(1000, 700)
        self._state.restore(self, [self.split])

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._state.save(self, [self.split])
        event.accept()
        self.closed.emit()
