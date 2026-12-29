"""Cutscenes of the editor: storing them, changing them, and what is said about them."""

import struct
from dataclasses import replace
from itertools import islice

import pytest
from cutscene_game import random_scene
from sound_program import load, play_song, step

from ff4workshop.codecs import cutscene as codec
from ff4workshop.codecs.cutscene import pack_cutscene, unpack_cutscene
from ff4workshop.errors import DataError, ExportError
from ff4workshop.model.cutscene import (
    ROOM,
    WHOLE,
    Actor,
    Angle,
    CameraKey,
    Cutscene,
    Effect,
    End,
    Key,
    Kind,
    Start,
    Turn,
    Way,
)
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes import editing
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.colour_names import kind_choices
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, Choice
from ff4workshop.services.cutscenes.exporting import CUTSCENE_ROOM, cutscene_bytes
from ff4workshop.services.cutscenes.motion import camera_at, layer_at, place_at
from ff4workshop.services.cutscenes.sections import CutsceneSections
from ff4workshop.services.cutscenes.soundtrack import soundtrack, step_of
from ff4workshop.services.cutscenes.tracks import rows
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom, space_report
from ff4workshop.services.maps import Maps
from ff4workshop.services.sample_cutscenes import _SCENES
from ff4workshop.services.sound.memory import song_memory
from ff4workshop.services.sound.player import TrackMachine
from ff4workshop.services.sound.sequencer import Fade, Sequencer


@pytest.fixture
def book(session) -> CutsceneBook:
    session.set_expanded(True)
    return CutsceneBook(Events(Maps(session)))


def scene_of(*actors: Actor, length: int = 100, **more) -> Cutscene:
    return Cutscene(length, (CameraKey(0, 1600, 1600),), actors=actors, **more)


# Storing


@pytest.mark.parametrize("seed", range(60))
def test_scenes_are_stored_as_they_are(seed):
    scene = random_scene(seed)
    named = tuple(replace(actor, name=f"Schiff Ä {i}") for i, actor in enumerate(scene.actors))
    for one in (scene, replace(scene, actors=named, end=End.DARK)):
        assert unpack_cutscene(pack_cutscene(one)) == one


def test_scenes_of_the_first_version_can_be_read():
    """Two objects, a fade and explosions, as version 0.1 of the format had them."""
    head = struct.pack("<BBHBBBB", 1, 1, 300, 1 | 4 | 8, 1, 1, 2)
    camera = codec._CAMERA.pack(0, 100, 200, 5, Way.SOFT)
    actor = codec._ACTOR.pack(2, 6, WHOLE, 1, 16, 1, 1) + b"x" + codec._KEY.pack(9, 30, -40, 0, 2)
    fade = codec._EFFECT.pack(Kind.FADE_IN, 0, 30)
    blast = codec._EFFECT.pack(Kind.EXPLOSIONS, 40, 60) + bytes((120, 90, 4, 1, 2, 0, 1))
    scene = unpack_cutscene(head + camera + actor + fade + blast)
    assert (scene.world, scene.length, scene.end) == (1, 300, End.DARK)
    assert scene.angle is Angle.WHALE
    assert scene.actors == (Actor(2, 6, (Key(9, 30, -40, Way(0), Turn(2)),), WHOLE, True, 16, "x"),)
    assert scene.effects[1] == Effect(Kind.EXPLOSIONS, 40, 60, (120, 90, 4, 1, 2, 0, 1))
    assert unpack_cutscene(pack_cutscene(scene)) == scene


@pytest.mark.parametrize("cut", [0, 1, 5, 20, -1])
def test_damaged_data_is_refused(cut):
    data = pack_cutscene(random_scene(3))
    with pytest.raises(DataError):
        unpack_cutscene(data[:cut])


def test_projects_keep_them(book, rom, tmp_path):
    for name, make in _SCENES.items():
        book.new(make(), name)
    path = tmp_path / "test.ff4proj"
    book.session.save(path)
    other = CutsceneBook(Events(Maps(Session.open(path))))
    assert other.numbers() == book.numbers() and len(other.numbers()) == len(_SCENES)
    for number in book.numbers():
        assert other.scene(number) == book.scene(number)
        assert other.title(number) == book.title(number)


# The list


def test_new_copy_rename_delete(book):
    first = book.new()
    assert first == 65 and book.title(first) == "New cutscene 1"
    book.rename(first, "Take-off")
    copy = book.copy(first)
    assert book.title(copy) == "Take-off, copy" and book.scene(copy) == book.scene(first)
    book.delete(first)
    assert book.numbers() == [copy] and book.new() == first
    for _ in range(2):
        book.session.undo()
    assert book.numbers() == [first, copy]
    assert book.exists(5) and not book.exists(200) and not book.exists(None)


def test_there_is_room_for_190(book):
    for _ in range(190):
        book.new()
    with pytest.raises(DataError, match="190"):
        book.new()
    assert cutscene_bytes(book.session) < CUTSCENE_ROOM / 3
    build_rom(book.session)


def test_there_is_room_for_many_real_ones(book):
    for i in range(80):
        book.new(list(_SCENES.values())[i % len(_SCENES)]())
    assert cutscene_bytes(book.session) < CUTSCENE_ROOM
    build_rom(book.session)


def test_what_an_event_plays_stays(book):
    number = book.new()
    table, event = "eventScript", 48
    book.session.separate(table, event)
    book.session.set_entry(table, event, bytes((0xFD, number, 0xFF)))
    assert [use.event for use in book.uses(number)] == [event]
    with pytest.raises(DataError, match="still plays it"):
        book.delete(number)


def test_they_need_the_large_rom(session):
    book = CutsceneBook(Events(Maps(session)))
    book.new()
    report = {use.name: use for use in space_report(session)}
    assert report["Cutscenes"].free < 0
    with pytest.raises(ExportError, match="Cutscenes need the expanded ROM"):
        build_rom(session)
    session.set_expanded(True)
    build_rom(session)


def test_too_many_are_refused(book):
    keys = tuple(Key(time * 10, time * 7 % 200, time * 5 % 180) for time in range(200))
    big = scene_of(*(Actor(1, 4, keys) for _ in range(5)), length=2100)
    for _ in range(16):
        book.new(big)
    report = {use.name: use for use in space_report(book.session)}
    assert report["Cutscenes"].free < 0
    with pytest.raises(ExportError, match="Cutscenes: There are .* bytes too many"):
        build_rom(book.session)
    huge = scene_of(*(Actor(1, 4, keys) for _ in range(20)), length=2100)
    for number in book.numbers():
        book.delete(number)
    book.new(huge, "Huge")
    with pytest.raises(ExportError, match='"Huge": It is too long'):
        build_rom(book.session)


def test_too_many_points_are_refused():
    keys = tuple(Key(time, 0, 0) for time in range(400))
    with pytest.raises(DataError, match="too many"):
        pack_cutscene(scene_of(Actor(1, 4, keys), length=500))


# Changing


def test_pulling_an_object_makes_a_path(book):
    scene = editing.add_actor(book.zoom, scene_of(), 1, 0)
    scene = editing.drag_actor(book.zoom, scene, 0, 50, 40, -20)
    actor = scene.actors[0]
    assert [key.time for key in actor.keys] == [0, 50]
    halfway = place_at(book.zoom, scene, actor, 25)
    assert (halfway.x - actor.keys[0].x, halfway.y - actor.keys[0].y) == (20, -10)
    # Again at the same time only moves the point.
    again = editing.drag_actor(book.zoom, scene, 0, 50, 1, 1)
    assert len(again.actors[0].keys) == 2


@pytest.mark.parametrize("seed", range(40))
def test_the_mouse_moves_things_as_far_as_itself(book, seed):
    """Objects on the ground and the camera use other measures than the screen."""
    scene = random_scene(seed)
    time = scene.length // 2
    for index, actor in enumerate(scene.actors):
        place = place_at(book.zoom, scene, actor, time)
        if place is None or not (20 < place.x < 230 and 60 < place.y < 200):
            continue
        moved = editing.drag_actor(book.zoom, scene, index, time, 12, 9)
        now = place_at(book.zoom, moved, moved.actors[index], time)
        assert abs(now.x - place.x - 12) <= 3 and abs(now.y - place.y - 9) <= 3


def test_moving_with_the_map_keeps_the_path(book):
    scene = scene_of(Actor(9, 4, (Key(0, 60, 100), Key(80, 180, 140))))
    scene = replace(scene, camera=(CameraKey(0, 1600, 1600), CameraKey(80, 1700, 1650, 8)))
    ground = editing.set_on_ground(book.zoom, scene, 0, True)
    for time in (0, 80):
        a, b = (place_at(book.zoom, s, s.actors[0], time) for s in (scene, ground))
        assert abs(a.x - b.x) <= 2 and abs(a.y - b.y) <= 2


def test_points(book):
    choice = Choice(ACTOR, 0)
    scene = scene_of(Actor(1, 4, (Key(10, 0, 0), Key(40, 90, 0, Way.WAIT), Key(70, 0, 0))))
    assert editing.move_key(scene, choice, 1, 5).actors[0].keys[1].time == 11
    assert editing.move_key(scene, choice, 1, 500).actors[0].keys[1].time == 69
    added = editing.add_key(scene, choice, 25)
    assert added.actors[0].keys[1] == Key(25, 45, 0)
    assert editing.remove_key(added, choice, 1) == scene
    one = scene_of(Actor(1, 4, (Key(10, 0, 0),)))
    assert editing.remove_key(one, choice, 0) == one
    ends = editing.set_until(scene, 0, 50)
    assert len(ends.actors[0].keys) == 2 and ends.actors[0].until == 50
    assert editing.set_until(ends, 0, 100).actors[0].until == WHOLE
    later = editing.shift_actor(scene, 0, 30)
    assert [key.time for key in later.actors[0].keys] == [30, 60, 90]


def test_the_camera_always_begins_at_the_start():
    scene = replace(scene_of(), camera=(CameraKey(0, 0, 0), CameraKey(50, 100, 0)))
    choice = Choice(CAMERA)
    assert editing.move_key(scene, choice, 0, 20) == scene
    assert editing.remove_key(scene, choice, 0).camera == (CameraKey(0, 100, 0),)


def test_the_other_view_looks_nearly_the_same():
    scene = replace(scene_of(), camera=(CameraKey(0, 0, 0, 12),))
    for angle in (Angle.WHALE, Angle.ABOVE):
        other = editing.set_angle(scene, angle)
        assert other.camera[0].zoom == 24
        assert editing.set_angle(other, Angle.AIRSHIP) == scene


def test_effects_stay_within_the_cutscene():
    scene = editing.new_cutscene(0, 0)
    longer = editing.set_length(scene, 600)
    assert longer.effects[1].end == 600 and longer.effects[1].length == 30
    scene = editing.add_effect(longer, Kind.EXPLOSIONS, 590)
    index = len(scene.effects) - 1
    assert scene.effects[index].end <= 600
    assert editing.move_effect(scene, index, 5000).effects[index].end <= 600
    assert editing.resize_effect(scene, index, 0).effects[index].length == 1
    assert editing.remove(scene, Choice(EFFECT, index)) == longer


# What is said about them


def test_problems(book):
    fast = replace(scene_of(), camera=(CameraKey(0, 0, 0), CameraKey(10, 1000, 0)))
    assert [p.stops for p in book.problems(fast)] == [True]
    many = scene_of(*(Actor(1, 4, (Key(0, i * 7, 50),), shadow=8) for i in range(17)))
    assert "34" in book.problems(many)[0].text
    sound = scene_of(effects=(Effect(Kind.SOUND, 5, 0, (47,)),), map_song=False)
    assert "sound 0" in book.problems(sound)[0].text and not book.problems(sound)[0].stops
    assert not book.problems(replace(sound, map_song=True))
    number = book.new(fast, "Too fast")
    with pytest.raises(ExportError, match="Too fast"):
        build_rom(book.session)
    book.delete(number)


@pytest.mark.parametrize("name", _SCENES)
def test_the_samples_have_no_problems(book, name):
    assert not [p for p in book.problems(_SCENES[name]()) if p.stops]


@pytest.mark.parametrize("name", _SCENES)
def test_every_value_can_be_changed_to_itself(book, name):
    number = book.new(_SCENES[name](), name)
    scene = book.scene(number)
    choices = [Choice(), Choice(CAMERA)]
    choices += [Choice(ACTOR, i) for i in range(len(scene.actors))]
    choices += [Choice(EFFECT, i) for i in range(len(scene.effects))]
    for choice in choices:
        for time in (0, scene.length // 2, scene.length - 1):
            for section in CutsceneSections(book, number, choice, time).all():
                for entry in section.entries:
                    value = entry.get()
                    if entry.choices:
                        assert value in [one for one, _ in entry.choices], entry.name
                    entry.set(value)
                    assert entry.get() == value, entry.name
                    book.put(number, scene, "Back")


def test_the_timeline_shows_everything(book):
    scene = _SCENES["ambush"]()
    found = rows(scene, book.events.labels)
    choices = {bar.choice for row in found for bar in row.bars}
    assert len(choices) == 1 + len(scene.actors) + len(scene.effects)
    names = [row.name for row in found]
    assert "Red Wings airship 3" in names and "Enterprise" in names


def test_objects_without_pictures_on_a_map_with_rooms(book):
    """The game has the characters of the map where the pictures of ships would be."""
    ship, party = Actor(1, 4, (Key(0, 9, 9),)), Actor(31, 0xF2, (Key(0, 9, 9),))
    camera = (CameraKey(0, 128, 256),)
    room = Cutscene(60, camera, ROOM, room=1, start=Start.HERE, end=End.STAY, actors=(party,))
    assert not [one for one in book.problems(room) if one.stops]
    for bad in (
        replace(room, actors=(party, ship)),
        replace(room, actors=(replace(party, shadow=9),)),
        editing.add_effect(replace(room, actors=()), Kind.LIGHTS, 0, (0, 9, 9, 1, 4, 8, 9, 9, 1)),
    ):
        assert [one for one in book.problems(bad) if one.stops and "only on the worlds" in one.text]
    assert "Enterprise" in dict(kind_choices(replace(room, world=0), 31)).values()
    assert "Enterprise" not in dict(kind_choices(room, 31)).values()


def test_layer_2_stays_where_it_was_moved():
    camera = (CameraKey(0, 128, 256),)
    scene = Cutscene(100, camera, ROOM, room=43, effects=(
        Effect(Kind.LAYER, 10, 20, (0, 8, -40, 8, 0)), Effect(Kind.LAYER, 60, 0, (5, 5, 5, 5, 1)),
    ))  # fmt: skip
    assert layer_at(scene, 9) is None
    found = [layer_at(scene, time) for time in (10, 20, 59, 60, 99)]
    assert [(one.right, one.down, one.alone) for one in found] == [
        (0, 8, False), (-20, 8, False), (-40, 8, False), (5, 5, True), (5, 5, True),
    ]  # fmt: skip


# Sound


def test_a_song_fades_out_as_in_the_game(rom, session):
    memory = song_memory(session, 24)
    chip, player = load(rom.data, memory), Sequencer(memory)
    play_song(chip)
    player.play_song()
    for number in range(1100):
        if number == 200:
            chip.send([(0x85, 0, 0, 0), (0, 0, 0, 0)])
            player.fade = Fade.OUT
        step(chip)
        player.step()
        if number not in (0, 200):
            assert chip.dsp == player.registers, number


def test_a_song_gets_quieter_and_loud_again_as_in_the_game(rom, session):
    memory = song_memory(session, 24)
    chip, player = load(rom.data, memory), Sequencer(memory)
    play_song(chip)
    player.play_song()
    # The last two are before the one before them is done, and nothing is left to do.
    orders = {200: Fade.HALF, 1000: Fade.UP, 1200: Fade.HALF, 1250: Fade.UP, 2000: Fade.UP}
    for number in range(2300):
        if fade := orders.get(number):
            chip.send([({Fade.HALF: 0x87, Fade.UP: 0x89}[fade], 0, 0, 0), (0, 0, 0, 0)])
            player.fade = fade
        step(chip)
        player.step()
        if number and number not in orders:
            assert chip.dsp == player.registers, number


def test_the_sound_begins_in_the_middle_like_from_the_start(session):
    scene = scene_of(length=300, effects=(
        Effect(Kind.SONG, 20, 0, (24,)), Effect(Kind.SOUND, 95, 0, (30,)),
        Effect(Kind.FADE_SONG, 100),
    ))  # fmt: skip
    whole = TrackMachine(soundtrack(session, scene, 0)).steps()
    late = TrackMachine(soundtrack(session, scene, 90)).steps()
    first = step_of(90)
    skipped = (step for step in whole if step[0] >= first)
    for a, b in islice(zip(skipped, late, strict=False), 300):
        assert a[0] == b[0]
        # The echo and what is still ringing are not in the late one at first.
    heard = [step for step in islice(late, 100) if any(step[1])]
    assert heard
    assert soundtrack(session, scene_of(), 0) is None


def test_the_camera_is_never_lost():
    """Times before the first point and after the last one."""
    scene = replace(scene_of(), camera=(CameraKey(0, 5, 5), CameraKey(20, 50, 50, 4)))
    assert camera_at(scene, 99) == camera_at(scene, 23)
