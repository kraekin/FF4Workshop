"""Blocks of tiles to paint with: those the user has kept, and those that are ready-made."""

from collections import Counter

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
from ff4workshop.services.painting import LAYER1, LAYER2, Pattern
from ff4workshop.services.ready_made import ReadyMade
from ff4workshop.services.room_styles import Border
from ff4workshop.services.scene import Scene
from ff4workshop.services.stamps import Stamp, StampLibrary
from ff4workshop.ui.kit import M, S, mark, set_margins
from ff4workshop.ui.map_picture import pattern_image

_STAMP = Qt.ItemDataRole.UserRole
_ICON = 56


class StampList(QWidget):
    """What is kept for the current tileset. RoomList shows rooms in the same way."""

    picked = Signal(object)
    """A stamp was clicked."""
    save_wanted = Signal()
    failed = Signal(str)

    KIND = "stamp"
    SAVE = "Save selection..."
    SAVE_TIP = "Keep the selected tiles to use again"
    EMPTY = "No stamps for this tileset yet. Select part of the map, then choose Save selection."

    def __init__(self) -> None:
        super().__init__()
        self._ready: ReadyMade | None = None
        self._library: StampLibrary | None = None
        self._scene: Scene | None = None
        self.stamps = QListWidget()
        self.stamps.setIconSize(QSize(_ICON, _ICON))
        self.stamps.itemClicked.connect(self._pick)
        self.stamps.currentItemChanged.connect(self._update)
        self.hint = mark(QLabel(wordWrap=True), role="hint")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.hint.setText(self.EMPTY)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.hint)
        self.pages.addWidget(self.stamps)
        self.save = QPushButton(self.SAVE)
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

    def set_ready(self, ready: ReadyMade) -> None:
        self._ready = ready

    def _ready_made(self) -> list[Stamp]:
        return self._ready.stamps(*self._scene.stamp_keys) if self._ready else []

    def _shown(self, stamp: Stamp) -> tuple[Pattern, str]:
        """The tiles to show for a stamp, and what to write under its name."""
        both = ", both layers" if len(stamp.pattern.layers) > 1 else ""
        return stamp.pattern, f"{stamp.pattern.width} by {stamp.pattern.height}{both}"

    def set_scene(self, scene: Scene) -> None:
        self._scene = scene
        self.reload()

    def set_can_save(self, on: bool) -> None:
        self.save.setEnabled(on)
        self.save.setToolTip(self.SAVE_TIP if on else "Select part of the map first")

    def reload(self) -> None:
        self.stamps.clear()
        try:
            found = self._library.for_tileset(*self._scene.stamp_keys)
        except WorkshopError as error:
            self.failed.emit(str(error))
            found = []
        ready = self._ready_made()
        if found and ready:
            self._add_heading("Your own")
        for stamp in found:
            self._add_item(stamp)
        if ready:
            self._add_heading("Ready-made")
        for stamp in ready:
            self._add_item(stamp)
        self.pages.setCurrentWidget(self.stamps if found or ready else self.hint)
        self._update()

    def _add_heading(self, text: str) -> None:
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        self.stamps.addItem(item)

    def _add_item(self, stamp: Stamp) -> None:
        pattern, text = self._shown(stamp)
        item = QListWidgetItem(self._icon(pattern), f"{stamp.name}\n{text}")
        item.setData(_STAMP, stamp)
        flags = self._scene.flags
        if any(flags[tile].trigger for _, tiles in pattern.layers for tile in set(tiles)):
            item.setToolTip("This has a door or chest tile. Add a door or chest there afterwards")
        self.stamps.addItem(item)

    def add(self, pattern: Pattern, border: Border | None = None) -> Stamp | None:
        name, ok = QInputDialog.getText(self, f"Save {self.KIND}", "Name")
        if not ok:
            return None
        made: list[Stamp] = []
        key = self._scene.stamp_keys[0]
        self._change(lambda: made.append(self._library.add(name, key, pattern, border)))
        return made[0] if made else None

    def _icon(self, pattern: Pattern) -> QIcon:
        image = pattern_image(self._scene, self._with_background(pattern))
        square = QImage(_ICON, _ICON, QImage.Format.Format_ARGB32_Premultiplied)
        square.fill(0)
        small = image.scaled(_ICON, _ICON, Qt.AspectRatioMode.KeepAspectRatio)
        painter = QPainter(square)
        painter.drawImage((_ICON - small.width()) // 2, (_ICON - small.height()) // 2, small)
        painter.end()
        icon, picture = QIcon(), QPixmap.fromImage(square)
        for mode in (QIcon.Mode.Normal, QIcon.Mode.Selected):
            # Otherwise Qt tints the picture of the selected one.
            icon.addPixmap(picture, mode)
        return icon

    def _with_background(self, pattern: Pattern) -> Pattern:
        """Parts of layer 1 are see-through. Show what the map has behind them."""
        behind = self._scene.layer(LAYER2)
        if behind is None or len(pattern.layers) > 1:
            return pattern
        usual = Counter(behind).most_common(1)[0][0]
        tiles = pattern.layers[0][1]
        layers = (LAYER1, tiles), (LAYER2, bytes([usual]) * len(tiles))
        return Pattern(pattern.width, pattern.height, layers)

    def _current(self) -> Stamp | None:
        item = self.stamps.currentItem()
        return item.data(_STAMP) if item else None

    def _update(self) -> None:
        stamp = self._current()
        why = f"Choose a {self.KIND} first" if stamp is None else ""
        if stamp and stamp.ready:
            why = f"You can only change a {self.KIND} that you have saved"
        for button in (self.rename, self.remove):
            button.setEnabled(not why)
            button.setToolTip(why)

    def _pick(self, item: QListWidgetItem) -> None:
        if item.data(_STAMP):
            self.picked.emit(item.data(_STAMP))

    def _rename(self) -> None:
        stamp = self._current()
        name, ok = QInputDialog.getText(self, f"Rename {self.KIND}", "Name", text=stamp.name)
        if ok:
            self._change(lambda: self._library.rename(stamp, name))

    def _remove(self) -> None:
        stamp = self._current()
        answer = QMessageBox.question(self, "FF4Workshop", f"Delete the {self.KIND} {stamp.name}?")
        if answer == QMessageBox.StandardButton.Yes:
            self._change(lambda: self._library.remove(stamp))

    def _change(self, work) -> None:
        try:
            work()
        except (WorkshopError, OSError) as error:
            self.failed.emit(str(error))
        self.reload()
