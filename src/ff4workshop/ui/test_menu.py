"""The Test menu, the right-click menu on the map, and the windows they open."""

from PySide6.QtCore import QPoint
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QDialog, QMenu, QMessageBox, QWidget

import ff4workshop
from ff4workshop.services.events import Clause, Script
from ff4workshop.services.world_rules import NAMES, Vehicle, vehicles
from ff4workshop.ui.battle_dialog import BattleDialog
from ff4workshop.ui.map_view import OBJECTS, TILES, MapView
from ff4workshop.ui.sheet_window import SheetWindow
from ff4workshop.ui.story_window import StoryWindow
from ff4workshop.ui.tester import Tester


class TestMenu(QMenu):
    __test__ = False  # Not a pytest class.

    def __init__(self, window: QWidget, tester: Tester, view: MapView) -> None:
        super().__init__("&Test", window)
        self._window = window
        self._tester = tester
        self._view = view
        self._open: dict[type, QDialog] = {}
        self.setToolTipsVisible(True)
        self.here = self._add("&Test here", self.test_here, "F5")
        self.here.setToolTip("Start the game on the tile you clicked last")
        self._add("Test &battle...", self.open_battles, "F6")
        self.addSeparator()
        self._add("&Story points...", self.open_story, "F7")
        self._add_option(
            "&Random battles",
            tester.random_battles,
            tester.set_random_battles,
            "Let random battles start during tests",
        )
        self._add_option(
            "Very strong &party",
            tester.strong_party,
            tester.set_strong_party,
            "Tests start with 9,999 HP, 999 MP and the best stats",
        )
        if not ff4workshop.PACKAGED:
            self.addSeparator()
            self._add("Test s&heet...", self.open_sheet, "F8")
        self.addSeparator()
        self._add("Choose &emulator...", tester.choose_emulator)
        view.menu_wanted.connect(self._show_map_menu)
        view.test_script.connect(self._test_script)

    def _add(self, text: str, slot, key: str = "") -> QAction:
        action = self.addAction(text)
        if key:
            action.setShortcut(key)
        action.triggered.connect(lambda: slot())
        return action

    def _add_option(self, text: str, on: bool, slot, tip: str) -> None:
        action = self.addAction(text)
        action.setCheckable(True)
        action.setChecked(on)
        action.setToolTip(tip)
        action.toggled.connect(slot)

    # Tests

    def test_here(self, vehicle: Vehicle = Vehicle.FOOT) -> None:
        if self._view.last_cell is None:
            QMessageBox.information(
                self._window,
                "FF4Workshop",
                "Click a tile on the map first. The test starts there.",
            )
            return
        self._tester.on_tile(self._view.scene.map.number, *self._view.last_cell, vehicle)

    def map_menu(self, x: int, y: int) -> QMenu:
        menu = QMenu(self._window)
        if self._view.mode == OBJECTS and self._view.objects.usable:
            self._view.objects.fill_menu(menu, x, y)
        elif self._view.mode == TILES and self._view.painter.usable:
            self._fill_tile_menu(menu, x, y)
        here = menu.addAction(f"Test here ({x}, {y})")
        here.triggered.connect(lambda: self.test_here())
        if (world := self._view.scene.map.world) is not None:
            ways = menu.addMenu("Test here with")
            ways.setToolTipsVisible(True)
            for vehicle in vehicles(world)[1:]:
                action = ways.addAction(NAMES[vehicle])
                action.setToolTip("It waits where you start. Press A to get in.")
                action.triggered.connect(lambda _=False, vehicle=vehicle: self.test_here(vehicle))
        menu.addAction(f"Tests start at: {self._tester.point.name}...").triggered.connect(
            self.open_story
        )
        return menu

    def _fill_tile_menu(self, menu: QMenu, x: int, y: int) -> None:
        painter = self._view.painter
        if painter.selection is not None:
            menu.addActions(self._view.tile_actions)
        if painter.clipboard is not None:
            menu.addAction("Paste here").triggered.connect(lambda: painter.paste_here(x, y))
        if not menu.isEmpty():
            menu.addSeparator()

    def _show_map_menu(self, x: int, y: int, place: QPoint) -> None:
        menu = self.map_menu(x, y)
        menu.exec(place)
        menu.deleteLater()

    def _test_script(self, script: Script, clause: Clause, run: bool) -> None:
        self._tester.script(self._view.scene.map.number, script, clause, run)

    # Windows

    def open_battles(self) -> None:
        self._show(BattleDialog, self._view.scene.map.number)

    def open_story(self) -> None:
        self._show(StoryWindow)

    def open_sheet(self) -> None:
        window = self._show(SheetWindow)
        if window:
            window.show_map.connect(self._view.open_map)

    def _show(self, kind: type[QDialog], *args) -> QDialog | None:
        """Open a window, or bring it to the front. Returns it when it is new."""
        window = self._open.get(kind)
        if window and window.isVisible() and kind is not BattleDialog:
            window.raise_()
            window.activateWindow()
            return None
        if window:
            window.close()
            window.deleteLater()
        self._open[kind] = window = kind(self._tester, *args, self._window)
        window.show()
        return window

    def close_windows(self) -> None:
        for window in self._open.values():
            window.close()
            window.deleteLater()
        self._open.clear()
