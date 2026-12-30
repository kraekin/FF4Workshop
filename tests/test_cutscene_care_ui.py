"""The window for cutscenes while something plays, or while something is not possible."""

import pytest
from test_cutscene_ui import cutscenes  # noqa: F401
from test_data_ui import window  # noqa: F401

from ff4workshop.errors import ExportError
from ff4workshop.model.cutscene import (
    ROOM,
    WHOLE,
    Actor,
    CameraKey,
    Effect,
    Key,
    Kind,
)
from ff4workshop.services.cutscenes import editing
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, Choice, new_cutscene
from ff4workshop.services.cutscenes.limits import circle_groups
from ff4workshop.services.cutscenes.object_commands import _object
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.export import build_rom
from ff4workshop.ui.camera_map import CameraMap, PlaceMap
from ff4workshop.ui.spot_dialog import SpotDialog

SHIP = 2


def choose(cutscenes, name: str, value) -> None:  # noqa: F811
    form = cutscenes.form
    form._put([entry.name for entry in form._entries].index(name), value)


def test_a_shadow_on_a_map_with_rooms(cutscenes):  # noqa: F811
    """There are no colours for it there. It is said, and can be put right."""
    cutscenes.new.click()
    cutscenes.put_object(SHIP)
    choose(cutscenes, "Shadow", 16)
    cutscenes.choose(Choice())
    choose(cutscenes, "World", ROOM)
    assert cutscenes.scene.is_room and "shadows" in cutscenes.problem.text()
    with pytest.raises(ExportError, match="shadows"):
        build_rom(cutscenes.book.session)
    cutscenes.choose(Choice(ACTOR, 0))
    choose(cutscenes, "Shadow", 0)
    assert "shadows" not in cutscenes.problem.text()


@pytest.mark.parametrize("number", [0, 1, 18, 35, 59, 64])
def test_every_original_with_shadows_on_a_map_with_rooms(cutscenes, number):  # noqa: F811
    cutscenes.refresh(number)
    choose(cutscenes, "World", ROOM)
    cutscenes.player.go(cutscenes.scene.length // 2)
    assert cutscenes.scene.is_room and cutscenes.problem.text()


def test_deleting_a_cutscene_while_it_plays(cutscenes, window):  # noqa: F811
    cutscenes.new.click()
    cutscenes.player.set_playing(True)
    cutscenes.delete.click()
    assert not cutscenes.player.playing and cutscenes.number != 65
    window._undo()
    cutscenes.refresh(65)
    cutscenes.player.set_playing(True)
    window._redo()
    assert not cutscenes.player.playing and cutscenes.number != 65


def test_a_new_cutscene_does_not_play_by_itself(cutscenes, window):  # noqa: F811
    cutscenes.new.click()
    for button in (cutscenes.new, cutscenes.copy):
        cutscenes.player.go(30)
        cutscenes.player.set_playing(True)
        before = cutscenes.number
        button.click()
        assert cutscenes.number == before + 1
        assert not cutscenes.player.playing and cutscenes.player.time == 0
        cutscenes.player.set_playing(True)
        window._undo()
        assert not cutscenes.player.playing and cutscenes.number == before


def test_the_form_never_shows_what_is_gone(cutscenes, window):  # noqa: F811
    cutscenes.new.click()
    cutscenes.put_object(SHIP)
    for remove in (cutscenes.remove.click, window._undo):
        cutscenes.choose(Choice(ACTOR, 0))
        assert "Looks like" in [entry.name for entry in cutscenes.form._entries]
        cutscenes.player.set_playing(True)
        remove()
        assert cutscenes.choice == Choice() and cutscenes.player.playing
        assert "Looks like" not in [entry.name for entry in cutscenes.form._entries]
        cutscenes.player.set_playing(False)
        if remove == cutscenes.remove.click:
            window._undo()


def test_changed_tiles_begin_where_the_camera_is_now(cutscenes):  # noqa: F811
    cutscenes.new.click()
    book, number = cutscenes.book, cutscenes.number
    camera = CameraKey(0, 1600, 2500), CameraKey(100, 2000, 2400)
    book.change(number, lambda scene: editing.replace(scene, camera=camera), "Test")
    cutscenes.refresh()
    cutscenes.player.go(100)
    cutscenes.put_effect(Kind.TILES)
    assert cutscenes.scene.effects[-1].values[:4] == (125, 150, 1, 1)


def choose_on_map(cutscenes, monkeypatch, x: int, y: int) -> None:  # noqa: F811
    def work(dialog) -> int:
        dialog._clicked(x, y)
        return dialog.DialogCode.Accepted

    monkeypatch.setattr(SpotDialog, "exec", work)
    cutscenes.form.findChild(PlaceMap).button.click()


def test_choosing_on_the_map_where_the_camera_is(cutscenes, monkeypatch):  # noqa: F811
    cutscenes.new.click()
    cutscenes.choose(Choice(CAMERA))
    before = cutscenes.scene
    for x, y in ((10, 20), (30, 40)):
        choose_on_map(cutscenes, monkeypatch, x, y)
        assert cutscenes.scene.camera == (CameraKey(0, x * 16, y * 16),)
    # Each choice is a step of its own.
    cutscenes.footer.undo.click()
    assert cutscenes.scene.camera == (CameraKey(0, 160, 320),)
    cutscenes.footer.undo.click()
    assert cutscenes.scene == before


def test_choosing_on_the_map_where_a_vehicle_is(cutscenes, monkeypatch):  # noqa: F811
    cutscenes.new.click()
    cutscenes.put_effect(Kind.PARK)
    before = cutscenes.scene.effects[-1].values
    choose_on_map(cutscenes, monkeypatch, 12, 34)
    assert cutscenes.scene.effects[-1].values == (*before[:2], 12, 34, *before[4:])


def test_the_small_map_has_the_colours_of_now(cutscenes, window):  # noqa: F811
    cutscenes.new.click()
    cutscenes.choose(Choice(CAMERA))
    small = cutscenes.form.findChild(CameraMap)
    before = small._image.copy()
    session = window.session
    with session.step("Test"):
        session.set_entry("worldPalettes", 0, bytes(len(session.entries("worldPalettes")[0])))
    cutscenes.refresh()
    assert cutscenes.form.findChild(CameraMap)._image != before
    window._undo()
    cutscenes.refresh()
    assert cutscenes.form.findChild(CameraMap)._image == before


def test_a_long_cutscene_is_quick_to_change(cutscenes):  # noqa: F811
    """Only the objects that are different are worked out again."""
    cutscenes.new.click()
    length = 1800
    actors = tuple(
        Actor(SHIP, 6, (Key(0, 20 + i * 3, 40 + i * 4), Key(length - 1, 200 - i, 150)), WHOLE,
              on_ground=i % 2 == 0)
        for i in range(20)
    )  # fmt: skip
    scene = editing.replace(new_cutscene(1600, 2500), length=length, actors=actors)
    cutscenes._change(scene, "Test", Choice(ACTOR, 0))
    before = _object.cache_info().misses
    cutscenes._change(editing.change_key(cutscenes.scene, Choice(ACTOR, 0), 0, x=7), "Test")
    assert _object.cache_info().misses == before + 1


def test_circles_use_what_is_free():
    def circle(start: int, length: int) -> Effect:
        return Effect(Kind.LIGHTS, start, length, (0, 9, 9, 21, 31, 1, 9, 9, 2))

    scene = editing.replace(new_cutscene(0, 0), effects=(
        circle(60, 40), circle(0, 110), circle(10, 10), circle(25, 10), circle(40, 10),
        circle(61, 5), circle(62, 5), circle(63, 5),
    ))  # fmt: skip
    assert [group for _, group in circle_groups(scene)] == [0, 1, 1, 1, 1, 2, 3, None]


def test_tiles_beyond_the_edge_of_a_map_are_on_its_other_side(window):  # noqa: F811
    pictures = CutscenePictures(window.session)
    scene = editing.replace(
        new_cutscene(0, 0), world=ROOM, room=16, camera=(CameraKey(0, 16 * 16, 16 * 16),),
        length=60,
    )  # fmt: skip
    pieces = pictures.map_tiles(scene).pieces(2, 2, bytes((3, 5, 7, 9)))
    changed = editing.replace(scene, effects=(Effect(Kind.TILES, 0, 0, (31, 31, 2, 2, *pieces)),))
    pictures.draw(changed, 10)
    layer = pictures.room(16)._pictures[0]
    sizes = {len(one) for one in pictures.room(16)._pictures}
    assert sizes == {512 * 512} and layer
