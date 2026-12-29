"""Expanding the ROM from the windows that offer it."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QDialog, QFileDialog, QLabel, QMessageBox, QProgressBar

from ff4workshop.rom.space import EXPANDED_SIZE, POOLS
from ff4workshop.services.export import fits, space_report
from ff4workshop.services.painting import LAYER2
from ff4workshop.ui import room as room_module
from ff4workshop.ui import tester as tester_module
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.room import RoomDialog

OWN = 2


@pytest.fixture
def window(app, rom, tmp_path, monkeypatch):
    window = MainWindow()
    window.roms = []
    monkeypatch.setattr(tester_module, "launch", lambda *args: window.roms.append(args[2]))
    emulator = tmp_path / "emulator.exe"
    emulator.write_bytes(b"")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(emulator), ""))
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window.show()
    assert window.open_path(copy, OWN)
    window.view.canvas.set_animated(False)
    yield window
    window.session = None
    window.close()


@pytest.fixture
def press(monkeypatch):
    """Answer message boxes by the start of a button's text, and remember what they said."""
    said = []

    def answer(text: str) -> list[str]:
        def run(box: QMessageBox) -> int:
            said.append(f"{box.text()} {box.informativeText()}")
            button = next(b for b in box.buttons() if b.text().replace("&", "").startswith(text))
            button.click()
            return 0

        monkeypatch.setattr(QMessageBox, "exec", run)
        return said

    return answer


def fill(window) -> None:
    """Make the maps too big for the original size."""
    layouts = window.session.entries("mapLayouts1")
    window.session.set_entry("mapLayouts1", 0, layouts[0] + bytes(800))
    window._update()
    assert not fits(window.session)


def test_the_dialog_shows_every_part_and_changes_the_size(window):
    dialog = RoomDialog(window, window.session)
    assert dialog.original.isChecked()
    assert len(dialog._meters.findChildren(QProgressBar)) == len(POOLS)
    dialog.expanded.click()
    assert window.session.expanded and window.session.is_dirty
    bars = dialog._meters.findChildren(QProgressBar)
    assert len(bars) == len(space_report(window.session, True))
    dialog.original.click()
    assert not window.session.expanded


def test_the_original_size_must_still_fit(window):
    fill(window)
    dialog = RoomDialog(window, window.session)
    texts = [label.text() for label in dialog._meters.findChildren(QLabel)]
    assert any("bytes too many" in text for text in texts)
    dialog.expanded.click()
    assert not dialog.original.isEnabled()
    assert "Not enough" in dialog._why.text()


def test_the_status_bar_opens_the_dialog(window, monkeypatch):
    monkeypatch.setattr(QDialog, "exec", lambda dialog: dialog.expanded.click())
    before = window.space.text()
    window.space.click()
    assert window.session.expanded and window.space.text() != before
    assert window.undo.text() == "&Undo expand the rom"
    window.undo.trigger()
    assert not window.session.expanded and window.space.text() == before


def test_a_copy_that_needs_more_room(window, press):
    said = press("Expand and make a copy")
    view = window.view
    window.session.set_entry(
        "mapLayouts1", 0, window.session.entries("mapLayouts1")[0] + bytes(359)
    )
    assert len(view.editor.uses(OWN, LAYER2)) > 1
    assert view.may_paint(LAYER2) == (True, True)
    assert "Expanding the ROM to 2 MB makes room" in said[0]
    assert window.session.expanded and len(view.editor.uses(OWN, LAYER2)) == 1
    window.undo.trigger()
    assert not window.session.expanded and len(view.editor.uses(OWN, LAYER2)) > 1


@pytest.mark.parametrize("answer, expanded", [("Expand", True), ("Cancel", False)])
def test_export_offers_to_expand(window, press, monkeypatch, tmp_path, answer, expanded):
    target = tmp_path / "out.sfc"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
    fill(window)
    said = press(answer)
    window.export_as_rom()
    assert "Map layouts" in said[0] and len(said) == 1
    assert window.session.expanded == target.exists() == expanded
    if expanded:
        assert target.stat().st_size == EXPANDED_SIZE


def test_testing_offers_to_expand(window, press):
    fill(window)
    said = press("Cancel")
    assert not window.tester.on_tile(OWN, 16, 21) and window.roms == []
    press("Expand")
    assert window.tester.on_tile(OWN, 16, 21) and len(window.roms) == 1
    assert len(said) == 2 and window.session.expanded
    assert "Free space for maps" in window.space.text()


def test_no_question_when_it_fits(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda box: pytest.fail("Asked"))
    assert room_module.make_room(window, window.session)
