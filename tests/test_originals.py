"""The original cutscenes in the editor: showing them, changing them and putting them back."""

from dataclasses import replace

import pytest

from ff4workshop.codecs.cutscene import pack_cutscene, unpack_cutscene
from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import ON_MAP, ROOM, End, Kind, Start
from ff4workshop.services.cutscenes import editing, effect_places, room_editing
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, Choice
from ff4workshop.services.cutscenes.originals import ORIGINALS, original
from ff4workshop.services.cutscenes.sections import CutsceneSections
from ff4workshop.services.cutscenes.tracks import rows
from ff4workshop.services.data.forms import CHOICE, NUMBER, TIME
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps

LIST = 0x102000


@pytest.fixture
def book(session) -> CutsceneBook:
    session.set_expanded(True)
    return CutsceneBook(Events(Maps(session)))


@pytest.mark.parametrize("number", ORIGINALS)
def test_an_original_is_stored_and_has_no_problems(book, number):
    scene = original(number)
    assert unpack_cutscene(pack_cutscene(scene)) == scene
    assert not any(problem.stops for problem in book.problems(scene))
    assert not book.is_changed(number) and book.scene(number) == scene
    assert len(book.pictures.draw(scene, scene.length // 2).pixels) == 256 * 224


@pytest.mark.parametrize("number", ORIGINALS)
def test_every_value_can_be_shown(book, number):
    """And a field can hold it, or looking at it would already change it."""
    scene = original(number)
    choices = [Choice(), Choice(CAMERA)]
    choices += [Choice(ACTOR, i) for i in range(len(scene.actors))]
    choices += [Choice(EFFECT, i) for i in range(len(scene.effects))]
    for choice in choices:
        at = scene.actors[choice.index].start if choice.what == ACTOR else 0
        for section in CutsceneSections(book, number, choice, at).all():
            for entry in section.entries:
                value = entry.get()
                if entry.shape == CHOICE:
                    assert value in dict(entry.choices), (choice, entry.name, value)
                elif entry.shape in (NUMBER, TIME) and entry.name != "Takes":
                    assert entry.least <= value <= entry.most, (choice, entry.name, value)
    names = [bar.choice for row in rows(scene, book.events.labels) for bar in row.bars]
    assert sorted(names, key=str) == sorted(choices[1:], key=str)


def test_changing_and_putting_back(book):
    session = book.session
    before = bytes(build_rom(session))
    book.change(3, lambda scene: replace(scene, length=scene.length + 60), "Longer")
    assert book.is_changed(3) and session.entries("cutscenes")[3]
    after = bytes(build_rom(session))
    pointers = [after[LIST + n * 2 : LIST + n * 2 + 2] for n in range(65)]
    # Only this one is no longer played by the game itself.
    assert [n for n, one in enumerate(pointers) if one != b"\xff\xff"] == [3]
    book.put_back(3)
    assert not book.is_changed(3) and bytes(build_rom(session)) == before
    # Changing it back by hand is the same.
    book.change(3, lambda scene: replace(scene, length=scene.length + 60), "Longer")
    book.put(3, original(3), "Shorter")
    assert not session.entries("cutscenes")[3]


def test_what_cannot_be_done(book):
    with pytest.raises(DataError, match="cannot be deleted"):
        book.delete(3)
    assert not book.exists(5) and book.exists(3) and not book.exists(65)


def test_a_copy_is_a_new_one(book):
    number = book.copy(8)
    assert number == 65 and book.scene(number) == original(8)
    assert book.title(number) == "Bomb Ring 2, copy" and not book.is_original(number)


def test_places_of_explosions(book):
    zoom, scene = book.zoom, original(54)
    index = next(i for i, e in enumerate(scene.effects) if e.kind is Kind.EXPLOSIONS)
    first, second = effect_places.spots(zoom, scene, index, 0)
    moved = effect_places.drag(zoom, scene, index, second.at, 0, 30, -10)
    a, b = effect_places.spots(zoom, moved, index, 0)
    assert a == first and abs(b.x - second.x - 30) <= 1 and abs(b.y - second.y + 10) <= 1
    # From the map to the screen and back, they stay where they are.
    free = effect_places.set_on_map(zoom, scene, index, 0, False)
    assert not free.effects[index].values[6] & ON_MAP
    assert [(s.x, s.y) for s in effect_places.spots(zoom, free, index, 0)] == [
        (first.x, first.y), (second.x, second.y)
    ]  # fmt: skip
    effect = scene.effects[index]
    for count in (4, 1, 3):
        effect = effect_places.set_count(effect, count)
        assert effect_places.count(effect) == count


def test_another_kind_of_map(book):
    scene = original(3)
    room = room_editing.set_world(scene, ROOM)
    assert room.is_room and room.start is Start.HERE and room.end is End.STAY
    assert len(room.camera) == 1 and not any(actor.on_ground for actor in room.actors)
    assert not any(effect.kind is Kind.TILES for effect in room.effects)
    room = room_editing.put_party(room, x=3 * 16 + 5, y=99999)
    assert (room.camera[0].x, room.camera[0].y) == (48, 31 * 16)
    back = room_editing.set_world(room, 1)
    assert not back.is_room and back.world == 1
    assert unpack_cutscene(pack_cutscene(room)) == room
    moon = room_editing.set_world(scene, 2)
    assert moon.camera == scene.camera and moon.world == 2


@pytest.mark.parametrize("number", [3, 49])
def test_choosing_map_tiles(book, number):
    """The pieces of a tile are the same as those that the map itself has."""
    scene = original(number)
    tiles = book.pictures.map_tiles(scene)
    values = tiles.at_camera(scene.camera[0])
    new = editing.add_effect(scene, Kind.TILES, 0, values)
    assert unpack_cutscene(pack_cutscene(new)) == new
    before = book.pictures.draw(scene, 0, actors=False)
    assert book.pictures.draw(new, 0, actors=False) == before
    other = (*values[:4], *tiles.pieces(1, 1, b"\x05"))
    changed = editing.add_effect(scene, Kind.TILES, 0, other)
    assert book.pictures.draw(changed, 0, actors=False) != before
    with pytest.raises(DataError, match="up to"):
        tiles.pieces(8, 8, bytes(64))


def test_circling_objects_have_limits(book):
    scene = replace(original(8), effects=())
    for time in range(4):
        scene = editing.add_effect(scene, Kind.LIGHTS, time * 10)
    few = [replace(one, values=(*one.values[:5], 4, *one.values[6:])) for one in scene.effects]
    scene = replace(scene, effects=tuple(few))
    assert not any(problem.stops for problem in book.problems(scene))
    scene = replace(scene, effects=(*scene.effects, replace(few[0], start=50)))
    assert [p.time for p in book.problems(scene) if p.stops] == [50]
    # One after another, there can be more.
    short = tuple(replace(one, start=i * 30, length=30) for i, one in enumerate(scene.effects))
    assert not any(problem.stops for problem in book.problems(replace(scene, effects=short)))
