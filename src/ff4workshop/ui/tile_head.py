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
    draw = Signal()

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
        self.look = QPushButton("Change its pieces...")
        self.look.clicked.connect(lambda: self.change_look.emit())
        self.picture_button = QPushButton("Edit picture...")
        self.picture_button.setToolTip("Draw this tile in the window for graphics")
        self.picture_button.clicked.connect(lambda: self.draw.emit())
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.look)
        buttons.addWidget(self.picture_button)
        buttons.addStretch(1)
        layout = set_margins(QVBoxLayout(self), 0, M)
        layout.addLayout(top)
        layout.addLayout(buttons)

    def show_tile(self, scene: Scene | WorldScene, tile: int, shared: str) -> None:
        image = pattern_image(scene, Pattern.single(tile))
        self.picture.setPixmap(QPixmap.fromImage(image.scaled(_PICTURE, _PICTURE)))
        self.name.setText(f"Tile {tile}")
        self.shared.setText(shared)
