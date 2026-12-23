"""The windows for monsters and battles, used the way a person does."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from test_data_ui import choose, opened, window  # noqa: F401

from ff4workshop.model.data_refs import AUTO, BATTLE, GROUP, MONSTER, SOLO, WORLD_GROUP, DataRef
from ff4workshop.services.data.script_lines import CASE, STEP, WHEN, Spot
from ff4workshop.ui.behaviour_table import BehaviourTable
from ff4workshop.ui.formation_view import FormationView, MonsterView

IMP, TRICKER = 0, 32
LEFT = Qt.MouseButton.LeftButton


def table(data, kind):
    return next(one for one in data.form._tables if isinstance(one, kind))


@pytest.mark.parametrize(
    "refs",
    [
        [DataRef(MONSTER, i) for i in (*range(0, 112, 9), 216, 223)],
        [DataRef(MONSTER, i) for i in range(113, 216, 9)],
        [DataRef(BATTLE, i) for i in (*range(0, 512, 37), 436)],
        [DataRef(k, i) for k in (GROUP, WORLD_GROUP) for i in (0, 9, 15)]
        + [DataRef(k, i) for k in (AUTO, SOLO) for i in (0, 6, 7)],
    ],
    ids=["monsters", "bosses", "battles", "others"],
)
def test_pages_open(window, refs):  # noqa: F811
    for ref in refs:
        data = opened(window, ref)
        assert data.ref == ref
        assert data.test.isVisible() == (ref.kind in (BATTLE, AUTO, SOLO))
    assert not window.view.maps.session.is_dirty


def test_the_picture_of_a_monster(window):  # noqa: F811
    data = opened(window, DataRef(MONSTER, TRICKER))
    assert not table(data, MonsterView).pixmap().isNull()


def test_drag_a_monster(window):  # noqa: F811
    data = opened(window, DataRef(BATTLE, 4))
    view = table(data, FormationView)
    field, session = view.field, window.view.maps.session
    before = field.place_of(3)
    middle = field.area(3).center()
    QTest.mousePress(field, LEFT, pos=middle)
    QTest.mouseMove(field, middle + QPoint(48, -32))
    assert field.place_of(3) == (before[0] + 3, before[1] - 2), "it follows the mouse"
    assert not session.is_dirty, "it is stored when the button is released"
    QTest.mouseRelease(field, LEFT, pos=middle + QPoint(48, -32))
    field = table(data, FormationView).field
    assert field.place_of(3) == (before[0] + 3, before[1] - 2)
    QTest.keyClick(field, Qt.Key.Key_Left)
    assert field.place_of(3) == (before[0] + 2, before[1] - 2)
    session.undo()
    session.undo()
    assert not session.is_dirty


def test_a_boss_cannot_be_dragged(window):  # noqa: F811
    data = opened(window, DataRef(BATTLE, 222))
    field = table(data, FormationView).field
    middle = field.area(0).center()
    QTest.mousePress(field, LEFT, pos=middle)
    QTest.mouseMove(field, middle + QPoint(48, 32))
    QTest.mouseRelease(field, LEFT, pos=middle + QPoint(48, 32))
    assert not window.view.maps.session.is_dirty
    assert "always" in table(data, FormationView).hint.text()


def test_edit_a_script(window):  # noqa: F811
    data = opened(window, DataRef(MONSTER, IMP))
    script = table(data, BehaviourTable)
    count = script.tree.topLevelItemCount()
    assert not script.buttons["remove"].isEnabled()
    assert script.buttons["remove"].toolTip()
    script.buttons["case"].click()
    assert script.tree.topLevelItemCount() == count + 1
    assert script.spot.part == WHEN, "the new condition is chosen"
    script.buttons["step"].click()
    assert script.spot.part == STEP
    combo = script.form.field("Do")
    choose(combo, combo.itemData(combo.findText("Say something")))
    assert script.tree.currentItem().text(0).startswith("Say")
    script.buttons["remove"].click()
    script.choose(Spot(script.spot.case, CASE, 0))
    script.buttons["remove"].click()
    assert script.tree.topLevelItemCount() == count
    assert not data._books.is_changed(DataRef(MONSTER, IMP))


def test_a_new_name_reaches_the_battles(window):  # noqa: F811
    monsters, battles = (opened(window, DataRef(kind, 0)) for kind in (MONSTER, BATTLE))
    form = monsters.form
    name = next(f for e, f in zip(form._entries, form._fields, strict=True) if e.name == "Name")
    name.setText("Goblin")
    name.editingFinished.emit()
    assert "Goblin" in battles.list.item(0).text()


def test_links_from_the_map(window):  # noqa: F811
    view = window.view
    view.open_map(108)
    view.bottom.map_form.open_group.click()
    battles = next(w for k, w in window.data.windows.items() if k.key == "battles")
    assert battles.ref == DataRef(GROUP, view.bottom.map_form._battles.group(108))


def test_test_battle(window, monkeypatch):  # noqa: F811
    started = []
    monkeypatch.setattr(window.tester, "battle", lambda *values: started.append(values[0]))
    opened(window, DataRef(BATTLE, 222)).test.click()
    opened(window, DataRef(SOLO, 3)).test.click()
    assert started == [222, 241]
