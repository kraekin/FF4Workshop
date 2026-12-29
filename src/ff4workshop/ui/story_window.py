"""Choosing how far the player has come when a test starts."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import ff4workshop
from ff4workshop.errors import WorkshopError
from ff4workshop.services.saves import SavedGame, read_saves
from ff4workshop.services.story import StoryPoint
from ff4workshop.services.test_sheet import story_check_id
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.tester import WORKS, Tester

_POINT = Qt.ItemDataRole.UserRole


class StoryWindow(QDialog):
    def __init__(self, tester: Tester, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tester = tester
        self._state = WindowState("story")
        self.setWindowTitle("Story points")
        self.setMinimumSize(620, 420)
        self.resize(760, 560)
        self._build()
        self._state.restore(self)
        self.reload(tester.point.name)

    def _build(self) -> None:
        self.points = QListWidget()
        self.points.setMinimumWidth(230)
        self.points.currentItemChanged.connect(self._show)
        self.points.itemDoubleClicked.connect(lambda: self._use())
        self.import_save = QPushButton("Import save...")
        self.import_save.setToolTip("Use a battery save (.srm) as a starting point")
        self.import_save.clicked.connect(self._import)
        self.remove = QPushButton("Remove")
        self.remove.clicked.connect(self._remove)
        under = set_margins(QHBoxLayout(), 0, M)
        under.addWidget(self.import_save)
        under.addWidget(self.remove)
        under.addStretch(1)
        left = set_margins(QVBoxLayout(), 0, M)
        left.addWidget(self.points, 1)
        left.addLayout(under)

        self.name = mark(QLabel(), role="heading")
        self.checked = mark(QLabel(wordWrap=True), role="hint")
        self.rows = set_margins(QFormLayout(), 0, M)
        self.use = QPushButton("Use for tests")
        self.use.setToolTip("Every test from now on uses this party, items and switches")
        self.use.clicked.connect(self._use)
        self.start = mark(QPushButton("Start here"), primary=True)
        self.start.setToolTip("Play from this point now")
        self.start.clicked.connect(lambda: self._tester.story_point(self._current()))
        self.start.setDefault(True)
        for button in (self.import_save, self.remove, self.use):
            button.setAutoDefault(False)
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addStretch(1)
        buttons.addWidget(self.use)
        buttons.addWidget(self.start)
        right = set_margins(QVBoxLayout(), 0, M)
        right.addWidget(self.name)
        right.addWidget(self.checked)
        right.addLayout(self.rows)
        right.addStretch(1)
        right.addLayout(buttons)

        layout = set_margins(QHBoxLayout(self), XL, L)
        layout.addLayout(left, 2)
        layout.addLayout(right, 3)

    def reload(self, name: str = "") -> None:
        self.points.clear()
        for point in self._tester.points():
            item = QListWidgetItem(point.name, self.points)
            item.setData(_POINT, point)
            if point.name == name:
                self.points.setCurrentItem(item)
        if self.points.currentItem() is None:
            self.points.setCurrentRow(0)

    def _current(self) -> StoryPoint | SavedGame:
        return self.points.currentItem().data(_POINT)

    def _show(self) -> None:
        if self.points.currentItem() is None:
            return
        point = self._current()
        saved = isinstance(point, SavedGame)
        self.name.setText(point.name)
        if saved:
            text = "An imported save."
        elif self._tester.result(story_check_id(point)) == WORKS:
            text = "You have checked this one in the game."
        else:
            text = "Worked out from the game's scripts."
            if not ff4workshop.PACKAGED:
                text += " Not checked in the game yet."
        self.checked.setText(text)
        self.remove.setEnabled(saved)
        self.remove.setToolTip("" if saved else "Only imported saves can be removed")
        in_use = point.name == self._tester.point.name
        self.use.setEnabled(not in_use)
        self.use.setText("Used for tests" if in_use else "Use for tests")
        while self.rows.rowCount():
            self.rows.removeRow(0)
        try:
            rows = self._tester.service.summary(point)
        except WorkshopError as error:
            rows = [("Problem", str(error))]
        for label, value in rows:
            text = QLabel(value, wordWrap=True)
            text.setTextFormat(Qt.TextFormat.PlainText)
            title = mark(QLabel(label), role="hint")
            title.setAlignment(Qt.AlignmentFlag.AlignTop)
            text.setAlignment(Qt.AlignmentFlag.AlignTop)
            self.rows.addRow(title, text)

    def _use(self) -> None:
        self._tester.use(self._current())
        self._show()

    def _import(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self,
            "Import save",
            self._state.value("folder", str(Path.home()), str),
            "Battery saves (*.srm *.sav);;All files (*)",
        )
        if name:
            self._state.set_value("folder", str(Path(name).parent))
            self.import_file(Path(name))

    def import_file(self, path: Path) -> None:
        """Keep every saved game in a battery save file."""
        try:
            added = [
                self._tester.library.add(f"{path.stem} - {save.name}", save)
                for save in read_saves(path)
            ]
        except (WorkshopError, OSError) as error:
            box = QMessageBox(
                QMessageBox.Icon.Warning,
                "FF4Workshop",
                "This save cannot be imported.",
                parent=self,
            )
            box.setInformativeText(str(error))
            box.exec()
            return
        self.reload(added[0].name)

    def _remove(self) -> None:
        point = self._current()
        answer = QMessageBox.question(
            self,
            "FF4Workshop",
            f"Remove {point.name}? The save file you imported it from is not changed.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._tester.library.remove(point)
            self._tester.changed.emit()
            self.reload()

    def done(self, result: int) -> None:
        self._state.save(self)
        super().done(result)
