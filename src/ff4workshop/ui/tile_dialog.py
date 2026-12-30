"""Choosing where the camera goes, on the map where an event happens."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget

from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import open_scene
from ff4workshop.ui.kit import ACCENT, XL, L, mark, set_margins
from ff4workshop.ui.spot_dialog import PlaceCanvas

_LEFT, _TOP, _WIDTH, _HEIGHT = 7, 7, 16, 14
"""The part of a map on the screen, in tiles. The camera looks at the eighth one."""


class CameraCanvas(PlaceCanvas):
    """Shows with a frame what is on the screen in the game."""

    def __init__(self) -> None:
        super().__init__()
        self.place = (0, 0)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        size, corner = self.cell_size, self.origin()
        x, y = self.place
        frame = QRectF(corner.x() + (x - _LEFT) * size, corner.y() + (y - _TOP) * size,
                       _WIDTH * size, _HEIGHT * size)  # fmt: skip
        painter = QPainter(self.viewport())
        for colour, width in (("#000000", 4), (ACCENT, 2)):
            painter.setPen(QPen(QColor(colour), width))
            painter.drawRect(frame)
        painter.end()


class TileDialog(QDialog):
    def __init__(self, parent: QWidget, maps: Maps, number: int, place: tuple[int, int]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Where the camera goes")
        self._map = maps.get(number)
        self.place = self._map.grid.nearest(*place)
        layout = set_margins(QVBoxLayout(self), XL, L)
        name = mark(QLabel(self._map.name), role="heading")
        name.setTextFormat(Qt.TextFormat.PlainText)
        self.canvas = CameraCanvas()
        self.canvas.set_scene(open_scene(maps, self._map))
        self.canvas.clicked.connect(self._clicked)
        self.note = mark(QLabel(wordWrap=True), role="hint")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.use = buttons.addButton("Use this place", QDialogButtonBox.ButtonRole.AcceptRole)
        self.use.setDefault(True)
        # The default button has bolder text, which it does not plan for.
        self.use.setMinimumWidth(self.use.sizeHint().width() + 2 * L)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(name)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.note)
        layout.addWidget(buttons)
        self.setMinimumSize(560, 460)
        self.resize(820, 680)
        self._refresh()
        self.canvas.show_cell(*self.place)

    def _clicked(self, x: int, y: int) -> None:
        self.place = (x, y)
        self._refresh()

    def _refresh(self) -> None:
        x, y = self.canvas.place = self.place
        self.note.setText(
            f"The camera looks at {x}, {y}. The frame is what the player sees. Click to move it, "
            "drag the map to look around, and use the wheel to zoom."
        )
        self.canvas.viewport().update()
