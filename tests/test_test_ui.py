"""The Test menu and its windows, with the emulator replaced by a recorder."""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from ff4workshop.rom.address import to_offset
from ff4workshop.services.emulator import TEST_ROM_NAME, EmulatorError, launch
from ff4workshop.services.game_state import SIZE
from ff4workshop.services.saves import checksum
from ff4workshop.ui import tester as tester_module
from ff4workshop.ui.battle_dialog import BattleDialog
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_view import EVENTS
from ff4workshop.ui.sheet_window import SheetWindow
from ff4workshop.ui.story_window import StoryWindow

STATE = to_offset(0x3F9000)


@pytest.fixture
def window(app, rom, tmp_path, monkeypatch):
    window = MainWindow()
    window.roms = []
    monkeypatch.setattr(
        tester_module, "launch", lambda emulator, folder, rom: window.roms.append(rom)
    )
    emulator = tmp_path / "emulator.exe"
    emulator.write_bytes(b"")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(emulator), ""))
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window.show()
    assert window.open_path(copy, 0)
    window.view.canvas.set_animated(False)
    yield window
    window.close()


def start_of(rom: bytes) -> tuple[int, int, int]:
    state = rom[STATE : STATE + SIZE]
    return state[0x702] + 256 * state[0x701], state[0x706], state[0x707]


def test_test_here_from_the_map_menu(window):
    window.view.canvas.menu_wanted.disconnect(window.view._menu_wanted)
    window.view.last_cell = (11, 20)
    menu = window.tests.map_menu(11, 20)
    assert menu.actions()[0].text() == "Test here (11, 20)"
    menu.actions()[0].trigger()
    assert start_of(window.roms[-1]) == (0, 11, 20)
    assert window.tester.emulator.name == "emulator.exe"


def test_right_click_asks_for_the_menu(window, monkeypatch):
    seen = []
    monkeypatch.setattr(window.tests, "map_menu", lambda x, y: seen.append((x, y)) or FakeMenu())
    window.view.canvas.menu_wanted.emit(3, 4, QPoint(0, 0))
    assert seen == [(3, 4)]
    assert window.view.last_cell == (3, 4)


class FakeMenu:
    def exec(self, place):
        pass

    def deleteLater(self):  # noqa: N802
        pass


def test_test_here_needs_a_tile(window, monkeypatch):
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: told.append(args[-1]))
    window.tests.test_here()
    assert told and not window.roms


def test_testing_a_script(window):
    view = window.view
    drawer = view.drawer
    window.modes.actions()[EVENTS].setChecked(True)
    assert not drawer.run.isEnabled() and drawer.run.toolTip()
    view.open_map(43)
    scripts = view.events.on_map(view.scene.map)
    script = next(s for s in scripts if any(c.event == 0x12 for c in s.clauses))
    view.show_object(script.source)
    assert drawer.run.isEnabled()
    drawer.run.click()
    drawer.beside.click()
    ran, beside = window.roms
    assert ran[STATE + 0x7FB] == 2 and beside[STATE + 0x7FB] == 1
    assert start_of(ran) == start_of(beside)


def test_choosing_a_story_point(window):
    window.tests.open_story()
    dialog = window.tests._open[StoryWindow]
    dialog.points.setCurrentRow(5)
    name = dialog._current().name
    dialog.use.click()
    assert window.tester.point.name == name
    assert name in window.testing_as.text()
    dialog.start.click()
    assert len(window.roms) == 1


def test_importing_and_removing_a_save(window, tmp_path, monkeypatch):
    tester = window.tester
    state = tester.service.story.state_at(tester.points()[2])
    state.place(44, 8, 9)
    slot = bytearray(state.data)
    slot[0x7FC:0x7FE] = checksum(slot).to_bytes(2, "little")
    path = tmp_path / "mine.srm"
    path.write_bytes(bytes(slot) + bytes(SIZE * 3))
    window.tests.open_story()
    dialog = window.tests._open[StoryWindow]
    dialog.import_file(path)
    assert dialog._current().name == "mine - Slot 1"
    dialog.start.click()
    assert start_of(window.roms[-1]) == (44, 8, 9)
    dialog.use.click()
    assert dialog.remove.isEnabled()
    yes = QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", lambda *args: yes)
    dialog.remove.click()
    assert tester.library.all() == []
    assert tester.point.name == tester.points()[0].name
    assert path.exists()


def test_choosing_a_battle(window):
    window.tests.open_battles()
    dialog = window.tests._open[BattleDialog]
    dialog.search.setText("d.mist")
    assert dialog.battles.currentItem().text().startswith("222")
    dialog.start.click()
    assert len(window.roms) == 1
    dialog.search.setText("nothing like this")
    assert not dialog.start.isEnabled()


@pytest.mark.parametrize("part", range(4))
def test_every_check_starts(window, part, monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, error, trace: errors.append(kind))
    window.tests.open_sheet()
    dialog = window.tests._open[SheetWindow]
    total = on_purpose = 0
    for index in range(dialog.sheet.count()):
        dialog.sheet.setCurrentIndex(index)
        for row in range((part - index) % 4, dialog.checks.topLevelItemCount(), 4):
            dialog.checks.setCurrentItem(dialog.checks.topLevelItem(row))
            on_purpose += dialog.checks.currentItem().text(0) == "An error on purpose"
            dialog.start.click()
            total += 1
    assert len(window.roms) + len(errors) == total
    assert errors == [RuntimeError] * on_purpose


@pytest.mark.parametrize("packaged", [False, True])
def test_the_sheets_are_only_for_development(app, monkeypatch, packaged):
    monkeypatch.setattr("ff4workshop.PACKAGED", packaged)
    window = MainWindow()
    names = [action.text() for action in window.tests.actions()]
    keys = [action.shortcut().toString() for action in window.tests.actions()]
    assert ("Test s&heet..." in names) == ("F8" in keys) == (not packaged)
    assert {"&Test here", "Test &battle...", "&Story points...", "Choose &emulator..."} <= {*names}
    window.close()


def test_results_are_kept(window):
    window.tests.open_sheet()
    dialog = window.tests._open[SheetWindow]
    dialog.buttons["problem"].click()
    dialog.note.setText("Wrong music")
    dialog._copy()
    assert "Problem. Wrong music" in QApplication.clipboard().text()
    dialog.close()
    window.tests.open_sheet()
    dialog = window.tests._open[SheetWindow]
    assert dialog.buttons["problem"].isChecked()
    assert dialog.note.text() == "Wrong music"


def test_a_missing_emulator_is_reported(tmp_path):
    with pytest.raises(EmulatorError):
        launch(tmp_path / "gone.exe", tmp_path, b"rom")
    assert not (tmp_path / TEST_ROM_NAME).exists()
