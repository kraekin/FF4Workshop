"""The list of places where something is used, with a button to go there."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QPushButton, QTreeWidget, QTreeWidgetItem

from ff4workshop.services.data.uses import Found
from ff4workshop.services.use import Use
from ff4workshop.ui.kit import COLORS

_DATA = Qt.ItemDataRole.UserRole


class UseTree(QTreeWidget):
    follow = Signal(int, int, int, object)
    """Go to a map and tile, and to an event there."""
    open_event = Signal(int)
    show_data = Signal(object)

    def __init__(self) -> None:
        super().__init__(headerHidden=True, indentation=16, uniformRowHeights=True)
        self.setHorizontalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.setMinimumHeight(70)
        self.go = QPushButton("Go there", autoDefault=False)
        self.itemDoubleClicked.connect(lambda: self._go())
        self.currentItemChanged.connect(lambda: self._show_go())
        self.go.clicked.connect(self._go)

    def show_uses(self, found: Found) -> None:
        self.clear()
        for title, uses in found.items():
            top = QTreeWidgetItem(self, [title])
            for use in uses:
                item = QTreeWidgetItem(top, [use.text])
                item.setToolTip(0, use.text)
                item.setData(0, _DATA, use)
            top.setExpanded(True)
        if not found:
            top = QTreeWidgetItem(self, ["No uses found."])
            top.setForeground(0, QColor(COLORS["text_dim"]))
        self._show_go()

    @property
    def use(self) -> Use | None:
        item = self.currentItem()
        return item.data(0, _DATA) if item else None

    def _show_go(self) -> None:
        use = self.use
        ready = use is not None and bool(use.place or use.event or use.data)
        self.go.setEnabled(ready)
        self.go.setToolTip(
            "Show it. A double-click does the same" if ready
            else "There is nothing to open for this one" if use
            else "Choose a place in the list first"
        )  # fmt: skip

    def _go(self) -> None:
        use = self.use
        if use is None:
            return
        if use.data:
            self.show_data.emit(use.data)
        elif use.place:
            self.follow.emit(*use.place, use.event)
        elif use.event:
            self.open_event.emit(use.event)
