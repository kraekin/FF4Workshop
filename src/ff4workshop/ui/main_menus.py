"""The menus of the main window."""

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMessageBox

from ff4workshop import __version__
from ff4workshop.services.pictures.battle_pages import (
    BACKDROPS,
    BOSSES,
    CALLED,
    EFFECTS,
    MONSTERS,
    PARTY,
    PORTRAITS,
)
from ff4workshop.services.pictures.map_pages import (
    LIGHT,
    MOVING,
    SPRITES,
    TILES,
    VEHICLES,
    WORLD,
)
from ff4workshop.services.pictures.screen_pages import SCREENS
from ff4workshop.services.sound.book import GROUPS as SOUND_GROUPS
from ff4workshop.ui import data_tool
from ff4workshop.ui.test_menu import TestMenu

_LATER = "Not made yet. It comes in a later version."
_GRAPHICS = (
    (TILES, WORLD, MOVING, LIGHT),
    (SPRITES, VEHICLES, PORTRAITS),
    (PARTY, MONSTERS, BOSSES, CALLED, BACKDROPS, EFFECTS),
    (SCREENS,),
)


class MainMenus:
    """A part of MainWindow."""

    def _action(self, text, slot=None, key=None, *, rom=True, check=None) -> QAction:
        action = QAction(text, self)
        if key:
            action.setShortcut(key)
        if check is not None:
            action.setCheckable(True)
            action.setChecked(check)
            if slot:
                action.toggled.connect(slot)
        elif slot:
            action.triggered.connect(lambda: slot())
        if slot is None:
            action.setEnabled(False)
            action.setToolTip(_LATER)
        elif rom:
            self._needs_rom.append(action)
        return action

    def _build_menus(self) -> None:
        keys = QKeySequence.StandardKey
        file = self.menuBar().addMenu("&File")
        file.addAction(
            self._action("&New project from ROM...", self.choose_rom, keys.New, rom=False)
        )
        file.addAction(self._action("&Open project...", self.choose_project, keys.Open, rom=False))
        file.addSeparator()
        self.save_action = self._action("&Save project", self.save, keys.Save)
        file.addAction(self.save_action)
        file.addAction(self._action("Save project &as...", self.save_as, "Ctrl+Shift+S"))
        file.addSeparator()
        file.addAction(self._action("&Export ROM...", self.export_as_rom, "Ctrl+E"))
        file.addAction(self._action("Export &patch...", self.export_as_patch))
        file.addAction(self._action("&Room in the ROM...", self.show_room))
        file.addSeparator()
        file.addAction(self._action("E&xit", self.close, "Ctrl+Q", rom=False))

        self.edit_menu = edit = self.menuBar().addMenu("&Edit")
        self.undo = self._action("&Undo", self._undo, keys.Undo, rom=False)
        self.redo = self._action("&Redo", self._redo, keys.Redo, rom=False)
        edit.addActions([self.undo, self.redo])

        self.view_menu = self.menuBar().addMenu("&View")
        data = self.menuBar().addMenu("&Game data")
        data.addAction(self._action("&Dialogue and text...", self.texts.open, "Ctrl+T"))
        data.addAction(self._action("S&witches and events...", self.switches.open, "Ctrl+K"))
        data.addSeparator()
        for kind, name, key in (
            (data_tool.ITEMS, "&Items", "Ctrl+I"),
            (data_tool.SPELLS, "S&pells and commands", None),
            (data_tool.SHOPS, "S&hops", None),
            (data_tool.CHARACTERS, "&Characters", None),
            (data_tool.MONSTERS, "&Monsters", "Ctrl+M"),
            (data_tool.BATTLES, "&Battles", "Ctrl+B"),
        ):
            data.addAction(self._action(f"{name}...", lambda k=kind: self.data.open(k), key))
        data.setToolTipsVisible(True)
        graphics = self.menuBar().addMenu("G&raphics")
        graphics.addAction(
            self._action("All &graphics and colours...", lambda: self.pictures.open(), "Ctrl+G")
        )
        graphics.addAction(self._action("&Battle animations...", lambda: self.animations.open()))
        for groups in _GRAPHICS:
            graphics.addSeparator()
            for name in groups:
                graphics.addAction(
                    self._action(f"{name}...", lambda name=name: self.pictures.open(group=name))
                )
        music = self.menuBar().addMenu("&Music")
        music.addAction(self._action("&Music and sound...", lambda: self.music.open(), "Ctrl+U"))
        music.addSeparator()
        for name in SOUND_GROUPS:
            music.addAction(
                self._action(f"{name}...", lambda name=name: self.music.open(group=name))
            )
        self.tests = TestMenu(self, self.tester, self.view)
        self.menuBar().addMenu(self.tests)
        self._needs_rom += self.tests.actions()
        about = self.menuBar().addMenu("&Help")
        about.addAction(self._action("&About FF4Workshop", self._about, rom=False))

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "About FF4Workshop",
            f"<b>FF4Workshop {__version__}</b><p>An editor for Final Fantasy IV on the SNES.</p>"
            "<p>Its data definitions come from the everything8215/ff4 disassembly. "
            "FF4Workshop is free software under the GPL, version 3.</p>",
        )
