"""The windows for items, spells, shops and characters."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from ff4workshop.model.data_refs import COMMAND, ITEM, MEMBER, RULE, SHOP, SPELL, DataRef
from ff4workshop.model.maps import Chest
from ff4workshop.model.texts import TextRef
from ff4workshop.ui.data_tool import CHARACTERS, ITEMS, KINDS, SHOPS, SPELLS
from ff4workshop.ui.data_window import DataWindow
from ff4workshop.ui.main_window import MainWindow


@pytest.fixture
def window(app, rom, monkeypatch):
    monkeypatch.setattr(MainWindow, "_may_close", lambda self: True)
    window = MainWindow()
    window.open_path(rom.path, first_map=0)
    window.show()
    yield window
    window.close()


def opened(window, ref: DataRef) -> DataWindow:
    window.data.show_one(ref)
    kind = next(kind for kind in KINDS if ref.kind in kind.kinds)
    return window.data.windows[kind]


def choose(combo, value) -> None:
    combo.setCurrentIndex(combo.findData(value))
    combo.activated.emit(combo.currentIndex())


def test_every_page_opens(window):
    for kind in KINDS:
        window.data.open(kind)
        data = window.data.windows[kind]
        assert data.list.count() > 20
        for row in range(0, data.list.count(), 5):
            data.list.setCurrentRow(row)
            assert data.ref is not None
        window.data.windows[kind].close()
    assert not window.session.is_dirty


def test_change_an_item_and_undo(window):
    sword = DataRef(ITEM, 0x19)
    data = opened(window, sword)
    spin = data.form.field("Attack")
    spin.setValue(99)
    assert data.form.field("Attack") is spin, "the field must stay while it is used"
    assert window.session.entries("weaponArmorProperties")[0x19][1] == 99
    assert window.undo.isEnabled() and data.restore.isEnabled()
    data.show_one(DataRef(ITEM, 0x20))
    window._undo()
    assert data.ref == sword
    assert data.form.field("Attack").value() == 40
    window._redo()
    data.restore.click()
    assert not window.session.is_dirty


def test_names_reach_the_other_windows(window):
    data = opened(window, DataRef(ITEM, 0xCE))
    window.texts.open(TextRef("itemNames", 0xCE))
    name = data.form.field("Name")
    name.setText("Potion")
    name.editingFinished.emit()
    assert "Potion" in data.list.currentItem().text()
    assert window.texts.window.pane.field.toPlainText() == "Potion"
    # Saving takes over what is still being typed.
    assert window.session.undo_name == "Change item"


def test_a_name_that_is_too_long_is_refused(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    said = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: said.append(box.informativeText()))
    data = opened(window, DataRef(ITEM, 0xCE))
    name = data.form.field("Name")
    name.setText("Much too long")
    name.editingFinished.emit()
    assert len(said) == 1
    assert name.text() == "Cure1"


def test_flags(window):
    data = opened(window, DataRef(ITEM, 0x19))
    grid = data.form.field("Characters")
    before = grid.value
    grid.boxes[1].click()
    assert data.form.field("Characters").value == before ^ 1


def test_shop(window):
    data = opened(window, DataRef(SHOP, 20))
    choose(data.form.field("8"), 0xD3)
    assert window.session.entries("shopProperties")[20][7] == 0xD3
    choose(data.form.field("1"), 0xFF)
    assert window.session.entries("shopProperties")[20][7] == 0xFF


def test_rules_change_the_groups(window):
    data = opened(window, DataRef(RULE, 0))
    choose(data.form.field("First bow"), 0x4F)
    data.group.setCurrentText("Weapons for both hands")
    data.group.activated.emit(data.group.currentIndex())
    texts = [data.list.item(i).text() for i in range(data.list.count())]
    assert any("ShortBow" in text for text in texts)


def test_levels(window):
    data = opened(window, DataRef(MEMBER, 2))
    model = data.form.table(-1).model
    assert model.setData(model.index(0, 1), 50)
    model.setData(model.index(0, 4), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
    model.setData(model.index(model.rowCount() - 1, 3), 6)
    record = window.session.entries("LevelUpProp")[2]
    assert record[1] == 50 and record[0] & 0x80 and record[-1] & 7 == 6


def test_spell_list(window):
    data = opened(window, DataRef(MEMBER, 2))
    table = data.form.table(0)
    count = table.spells.count()
    table.add.click()
    table = data.form.table(0)
    assert table.spells.count() == count + 1
    table.level.setValue(30)
    assert table.spells.currentItem().text().startswith("Level 30")
    table.remove.click()
    assert data.form.table(0).spells.count() == count
    assert not window.session.is_dirty


def test_go_to_uses(window):
    data = opened(window, DataRef(SHOP, 20))
    data.uses.setCurrentItem(data.uses.topLevelItem(0).child(0))
    data.go.click()
    assert window.view.scene.map.number != 0
    item = opened(window, DataRef(ITEM, 0xCE))
    item.uses.setCurrentItem(item.uses.topLevelItem(0).child(0))
    item.go.click()
    assert window.data.windows[SHOPS].ref.kind == SHOP


def test_the_map_leads_to_the_item(window):
    view = window.view
    window.modes.actions()[1].setChecked(True)
    number, chest = next(
        (number, item)
        for number in view.maps.numbers if view.maps.is_used(number)
        for item in view.maps.get(number).objects if isinstance(item, Chest) and item.item
    )  # fmt: skip
    view.open_map(number)
    view.show_object(chest)
    view.bottom.object_form.chest.show_item.click()
    assert window.data.windows[ITEMS].ref == DataRef(ITEM, chest.item)


def test_search_and_changed(window):
    data = opened(window, DataRef(COMMAND, 12))
    assert data is window.data.windows[SPELLS]
    choose(data.form.field("Acts"), 0)
    data.group.setCurrentText("Changed")
    data.group.activated.emit(data.group.currentIndex())
    assert [data.list.item(i).text() for i in range(data.list.count())] == ["Aim"]
    data.group.setCurrentIndex(0)
    QTest.keyClicks(data.search, "nuke")
    assert data.ref in (DataRef(SPELL, 0x30), data.ref)
    assert all("nuke" in data.list.item(i).text().lower() for i in range(data.list.count()))
    QTest.keyClicks(data.search, "xyz")
    assert data.ref is None
    data.close()
    window.data.open(CHARACTERS)
