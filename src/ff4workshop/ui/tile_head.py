"""The top of a tile's page: its picture, its number, and who else uses it."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ff4workshop.services.painting import Pattern
from ff4workshop.services.scene import Scene
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui.kit import L, M, S, mark, set_margins
from ff4workshop.ui.map_picture import pattern_image

_PICTURE = 48


class TileHead(QWidget):
    change_look = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.picture = QLabel()
        self.picture.setFixedSize(_PICTURE, _PICTURE)
        self.name = mark(QLabel(), role="heading")
        self.shared = mark(QLabel(wordWrap=True), role="hint")
        words = set_margins(QVBoxLayout(), 0, S)
        words.addWidget(self.name)
        words.addWidget(self.shared)
        top = set_margins(QHBoxLayout(), 0, L)
        top.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(words, 1)
        self.look = QPushButton("Change how it looks...")
        self.look.clicked.connect(lambda: self.change_look.emit())
        layout = set_margins(QVBoxLayout(self), 0, M)
        layout.addLayout(top)
        layout.addWidget(self.look, 0, Qt.AlignmentFlag.AlignLeft)

    def show_tile(self, scene: Scene | WorldScene, tile: int, shared: str) -> None:
        image = pattern_image(scene, Pattern.single(tile))
        self.picture.setPixmap(QPixmap.fromImage(image.scaled(_PICTURE, _PICTURE)))
        self.name.setText(f"Tile {tile}")
        self.shared.setText(shared)
