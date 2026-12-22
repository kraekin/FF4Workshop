"""Choosing the map that a new room starts as a copy of."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QSplitter, QVBoxLayout, QWidget

from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import Scene
from ff4workshop.ui.kit import XL, L, mark, set_margins
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_list import MapList


class NewRoomDialog(QDialog):
    def __init__(self, parent: QWidget | None, maps: Maps) -> None:
        super().__init__(parent)
        self.setWindowTitle("Make a new room")
        self._maps = maps
        self.like: int | None = None
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(QLabel("Start from a copy of"))
        self.list, self.canvas = MapList(), MapCanvas()
        self.canvas.message = "Choose a map"
        self.canvas.set_zoom(1)
        self.list.setMinimumWidth(170)
        split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        split.addWidget(self.list)
        split.addWidget(self.canvas)
        split.setStretchFactor(1, 1)
        split.setSizes([230, 530])
        layout.addWidget(split, 1)
        hint = "The new room gets its tiles, colours and music. Doors, chests and people stay out."
        layout.addWidget(mark(QLabel(hint, wordWrap=True), role="hint"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.make = buttons.addButton("Make the room", QDialogButtonBox.ButtonRole.AcceptRole)
        self.make.setDefault(True)
        self.make.setMinimumWidth(self.make.sizeHint().width() + 2 * L)
        self.make.setEnabled(False)
        self.make.setToolTip("Choose a map first")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setMinimumSize(620, 440)
        self.resize(820, 680)
        self.list.load(maps, [n for n in range(maps.count) if maps.is_used(n)])
        self.list.chosen.connect(self._choose)

    def _choose(self, number: int) -> None:
        self.like = number
        self.canvas.set_scene(Scene(self._maps, self._maps.get(number)))
        self.make.setEnabled(True)
        self.make.setToolTip("")


def choose_map(parent: QWidget, maps: Maps) -> int | None:
    """Ask for a map. None means the user does not want one."""
    dialog = NewRoomDialog(parent, maps)
    chosen = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return dialog.like if chosen else None
