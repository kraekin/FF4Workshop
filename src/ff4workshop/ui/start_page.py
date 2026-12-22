"""What the window shows before a ROM is open."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ff4workshop.ui.kit import L, M, mark


class StartPage(QWidget):
    open_rom = Signal()
    open_project = Signal()

    def __init__(self) -> None:
        super().__init__()
        text = QLabel(
            "Choose your copy of Final Fantasy II for the SNES, US version 1.1.\n"
            "The ROM is only read. Your changes are kept in a separate project file."
        )
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rom = mark(QPushButton("Choose ROM..."), primary=True)
        rom.clicked.connect(self.open_rom)
        project = QPushButton("Open project...")
        project.clicked.connect(self.open_project)
        buttons = QHBoxLayout()
        buttons.setSpacing(M)
        buttons.addStretch(1)
        buttons.addWidget(rom)
        buttons.addWidget(project)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setSpacing(L)
        layout.addStretch(1)
        layout.addWidget(text)
        layout.addLayout(buttons)
        layout.addStretch(1)
