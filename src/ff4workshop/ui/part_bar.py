"""Below the picture: the name of the pose or tile that is open, and all others."""

from PySide6.QtCore import Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ff4workshop.services.pictures.parts import Parts
from ff4workshop.ui.fields import ElidedLabel
from ff4workshop.ui.kit import M, mark, set_margins
from ff4workshop.ui.part_strip import PartStrip


class PartBar(QWidget):
    chosen = Signal(int)
    own_wanted = Signal()
    """The tile should get pieces that no other one shows."""

    def __init__(self) -> None:
        super().__init__()
        self.name = mark(QLabel(), role="heading")
        self.about = mark(ElidedLabel(), role="hint")
        self.own = QPushButton("Give it its own copy", autoDefault=False)
        self.strip = PartStrip()
        row = set_margins(QHBoxLayout(), 0, M)
        row.addWidget(self.name)
        row.addWidget(self.about, 1)
        row.addWidget(self.own)
        layout = set_margins(QVBoxLayout(self), 0, M)
        layout.addLayout(row)
        layout.addWidget(self.strip)
        self.strip.chosen.connect(self.chosen)
        self.own.clicked.connect(self.own_wanted)

    def load(self, image: QImage, columns: int, parts: Parts) -> None:
        self.strip.load(image, columns, parts)

    def show_part(
        self, name: str, about: str, selected: int | None, same: set[int], why_no_copy: str | None
    ) -> None:
        """Why_no_copy is None if copies make no sense here, and empty if one is possible."""
        self.name.setText(name)
        self.about.setText(about)
        self.strip.show_selected(selected, same)
        self.own.setVisible(why_no_copy is not None)
        self.own.setEnabled(not why_no_copy)
        self.own.setToolTip(
            f"{why_no_copy}." if why_no_copy
            else "Copy its shared pieces to free places, so that drawing changes only this tile"
        )  # fmt: skip
