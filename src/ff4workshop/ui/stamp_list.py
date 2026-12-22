"""Blocks of tiles the user has kept, for the current tileset."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.services.painting import Pattern
from ff4workshop.services.scene import Scene
from ff4workshop.services.stamps import Stamp, StampLibrary
from ff4workshop.ui.kit import M, S, mark, set_margins
from ff4workshop.ui.map_picture import pattern_image

_STAMP = Qt.ItemDataRole.UserRole
_ICON = 56


class StampList(QWidget):
    picked = Signal(object)
    save_wanted = Signal()
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._library: StampLibrary | None = None
        self._scene: Scene | None = None
        self.stamps = QListWidget()
        self.stamps.setIconSize(QSize(_ICON, _ICON))
        self.stamps.itemClicked.connect(self._pick)
        self.stamps.currentItemChanged.connect(self._update)
        self.hint = mark(QLabel(wordWrap=True), role="hint")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.hint.setText(
            "No stamps for this tileset yet. Select part of the map, then choose Save selection."
        )
        self.pages = QStackedWidget()
        self.pages.addWidget(self.hint)
        self.pages.addWidget(self.stamps)
        self.save = QPushButton("Save selection...")
        self.save.clicked.connect(self.save_wanted)
        self.rename = QPushButton("Rename")
        self.rename.clicked.connect(self._rename)
        self.remove = QPushButton("Delete")
        self.remove.clicked.connect(self._remove)
        buttons = set_margins(QHBoxLayout(), 0, S)
        buttons.addWidget(self.rename)
        buttons.addWidget(self.remove)
        layout = set_margins(QVBoxLayout(self), M, M)
        layout.addWidget(self.pages, 1)
        layout.addWidget(self.save)
        layout.addLayout(buttons)
        self.set_can_save(False)
        self._update()

    def set_library(self, library: StampLibrary) -> None:
        self._library = library

    def set_scene(self, scene: Scene) -> None:
        self._scene = scene
        self.reload()

    def set_can_save(self, on: bool) -> None:
        self.save.setEnabled(on)
        self.save.setToolTip(
            "Keep the selected tiles to use again" if on else "Select part of the map first"
        )

    def reload(self) -> None:
        self.stamps.clear()
        try:
            found = self._library.for_tileset(self._scene.map.graphics)
        except WorkshopError as error:
            self.failed.emit(str(error))
            found = []
        for stamp in found:
            size = f"{stamp.pattern.width} by {stamp.pattern.height}"
            both = ", both layers" if len(stamp.pattern.layers) > 1 else ""
            item = QListWidgetItem(self._icon(stamp.pattern), f"{stamp.name}\n{size}{both}")
            item.setData(_STAMP, stamp)
            self.stamps.addItem(item)
        self.pages.setCurrentWidget(self.stamps if found else self.hint)
        self._update()

    def add(self, pattern: Pattern) -> None:
        name, ok = QInputDialog.getText(self, "Save stamp", "Name")
        if ok:
            self._change(lambda: self._library.add(name, self._scene.map.graphics, pattern))

    def _icon(self, pattern: Pattern) -> QIcon:
        image = pattern_image(self._scene, pattern)
        square = QImage(_ICON, _ICON, QImage.Format.Format_ARGB32_Premultiplied)
        square.fill(0)
        small = image.scaled(_ICON, _ICON, Qt.AspectRatioMode.KeepAspectRatio)
        painter = QPainter(square)
        painter.drawImage((_ICON - small.width()) // 2, (_ICON - small.height()) // 2, small)
        painter.end()
        return QIcon(QPixmap.fromImage(square))

    def _current(self) -> Stamp | None:
        item = self.stamps.currentItem()
        return item.data(_STAMP) if item else None

    def _update(self) -> None:
        on = self._current() is not None
        for button in (self.rename, self.remove):
            button.setEnabled(on)
            button.setToolTip("" if on else "Choose a stamp first")

    def _pick(self, item: QListWidgetItem) -> None:
        self.picked.emit(item.data(_STAMP).pattern)

    def _rename(self) -> None:
        stamp = self._current()
        name, ok = QInputDialog.getText(self, "Rename stamp", "Name", text=stamp.name)
        if ok:
            self._change(lambda: self._library.rename(stamp, name))

    def _remove(self) -> None:
        stamp = self._current()
        answer = QMessageBox.question(self, "FF4Workshop", f"Delete the stamp {stamp.name}?")
        if answer == QMessageBox.StandardButton.Yes:
            self._change(lambda: self._library.remove(stamp))

    def _change(self, work) -> None:
        try:
            work()
        except (WorkshopError, OSError) as error:
            self.failed.emit(str(error))
        self.reload()
