"""What is at the edge of the screen, of the map and of the time, in the game's own code."""

from dataclasses import replace
from functools import lru_cache

import pytest
from cutscene_game import ROOM, TOWN, VARIABLES, moments, on_screen, play, with_scene
from test_cutscene_effects_game import other_pixels

from ff4workshop.model.cutscene import (
    ON_MAP,
    RING,
    CameraKey,
    Cutscene,
    Effect,
    End,
    Kind,
    Start,
    Way,
)
from ff4workshop.services.cutscenes.editing import new_cutscene
from ff4workshop.services.cutscenes.motion import camera_at
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.export import build_rom

X, Y = 1600, 2500
EXPLOSION_PARTS = 32


def both(rom, scene: Cutscene, **more):
    session = with_scene(rom, scene, **more)
    return play(bytes(build_rom(session))), CutscenePictures(session)


@pytest.mark.parametrize("way", [(520, 0), (-520, 0), (0, 500), (0, -500), (300, 300)])
def test_explosions_leave_the_screen_with_the_map(rom, way):
    """They must not come in again on the other side."""
    camera = CameraKey(0, X, Y), CameraKey(130, X + way[0], Y + way[1])
    blast = Effect(Kind.EXPLOSIONS, 0, 159, (X, Y, 8, 0, 0, 0, RING | ON_MAP))
    scene = replace(new_cutscene(X, Y), length=160, camera=camera, effects=(blast,))
    cpu, pictures = both(rom, scene)
    counts = []
    for time in moments(cpu):
        seen = {part[:3] for part in on_screen(cpu.ram, EXPLOSION_PARTS)}
        there = {
            (part.x, part.y, part.tile) for part in pictures.parts(scene, time) if part.y < 224
        }
        assert seen == there, time
        counts.append(len(seen))
    assert max(counts) > 15 and counts[-20:] == [0] * 20


@pytest.mark.parametrize("by", [(5, 0), (-8, 3), (0, 8), (16, 0)])
def test_the_camera_jumps_a_little_after_waiting(rom, by):
    camera = (
        CameraKey(0, X, Y), CameraKey(20, X + 30, Y, 0, Way.WAIT),
        CameraKey(21 if by[0] == 16 else 40, X + 30 + by[0] // 2, Y + by[1], 0, Way.WAIT),
        CameraKey(60, X + 30 + by[0] // 2 + by[0] % 8, Y),
    )  # fmt: skip
    scene = replace(new_cutscene(X, Y), length=80, camera=camera)
    cpu, _ = both(rom, scene)
    for time in moments(cpu):
        view = camera_at(scene, time)
        assert (cpu.word(VARIABLES + 4), cpu.word(VARIABLES + 7)) == (view.x, view.y), time


def test_circling_objects_one_after_another(rom):
    def circle(start: int, length: int, x: int) -> Effect:
        return Effect(Kind.LIGHTS, start, length, (0, x, 104, 21, 31, 1, 10, 90, 2))

    effects = (
        circle(60, 40, 200), circle(0, 110, 60), circle(10, 10, 80), circle(25, 10, 120),
        circle(40, 10, 160),
    )  # fmt: skip
    scene = replace(new_cutscene(X, Y), length=120, effects=effects)
    cpu, pictures = both(rom, scene)
    for time in moments(cpu):
        there = [(part.x, part.y) for part in pictures.parts(scene, time)]
        assert [part[:2] for part in on_screen(cpu.ram)] == there, time


def tiles(pictures, scene, start, x, y, across, down, tile=1) -> Effect:
    pieces = pictures.map_tiles(scene).pieces(across, down, bytes((tile,)) * (across * down))
    return Effect(Kind.TILES, start, 0, (x, y, across, down, *pieces))


@lru_cache(8)
def unlike(rom, scene, times, before: bytes) -> dict[int, int]:
    """How many pixels the preview has wrong at some times, such as people who walk about."""
    cpu, pictures = both(rom, scene, before=before)
    return {
        time: shown_otherwise(cpu, pictures.draw(scene, time)) for time in moments(cpu)
        if time in times
    }  # fmt: skip


def shown_otherwise(cpu, frame) -> int:
    count = cpu.ram[0x67A]
    while cpu.ram[0x67A] == count:
        cpu.go(frozenset(), 400)
    return other_pixels(cpu, frame)


def compare(rom, scene, times, before: bytes = TOWN) -> None:
    """The game shows what the preview shows. A changed tile would have 256 other pixels."""
    usual = unlike(rom, replace(scene, effects=()), times, before)
    cpu, pictures = both(rom, scene, before=before)
    changed = 0
    for time in moments(cpu):
        if time not in times:
            continue
        frame = pictures.draw(scene, time)
        assert abs(shown_otherwise(cpu, frame) - usual[time]) < 100, time
        plain = pictures.draw(replace(scene, effects=()), time)
        changed = max(changed, sum(map(int.__ne__, frame.pixels, plain.pixels)))
    assert changed >= 200, "nothing has changed at all"


PLACES = [
    (0, 0, 1, 1), (-3, -3, 1, 24 // 4), (2, -6, 1, 24), (-7, 1, 24, 1), (-2, -5, 2, 12),
    (-5, -4, 3, 8), (-2, -3, 4, 6), (-3, -2, 6, 4), (-7, 3, 12, 2),
]  # fmt: skip


@pytest.mark.parametrize("place", PLACES)
def test_every_size_of_tile_change_on_a_world(rom, place):
    scene = replace(new_cutscene(X, Y), length=30)
    pictures = CutscenePictures(with_scene(rom, scene))
    x, y, *size = place
    effect = tiles(pictures, scene, 10, X // 16 + x, Y // 16 + y, *size)
    compare(rom, replace(scene, effects=(effect,)), (14, 25))


def room(x: int, y: int) -> Cutscene:
    return replace(
        new_cutscene(X, Y), length=30, world=ROOM, room=16, start=Start.HERE, end=End.STAY,
        camera=(CameraKey(0, x * 16, y * 16),),
    )  # fmt: skip


@pytest.mark.parametrize("party", [(17, 20), (3, 25)])
@pytest.mark.parametrize("place", [*PLACES, (6, 2, 2, 2), (-1, 10, 2, 2), (-1, -9, 2, 1)])
def test_every_size_of_tile_change_on_a_map_with_rooms(rom, party, place):
    scene = room(*party)
    pictures = CutscenePictures(with_scene(rom, scene))
    x, y, *size = place
    effect = tiles(pictures, scene, 10, (party[0] + x) % 32, (party[1] + y) % 32, *size, 3)
    # One that can always be seen, so there is something to compare.
    other = tiles(pictures, scene, 10, party[0], party[1] + 2, 1, 1, 5)
    before = bytes((0xFE, 0x10, *party, 0))
    compare(rom, replace(scene, effects=(effect, other)), (14, 25), before=before)


def test_two_changes_at_the_same_time_and_one_far_away(rom):
    scene = replace(new_cutscene(X, Y), length=30)
    pictures = CutscenePictures(with_scene(rom, scene))
    x, y = X // 16, Y // 16
    effects = (
        tiles(pictures, scene, 10, x - 4, y, 2, 2), tiles(pictures, scene, 10, x + 3, y, 2, 2),
        tiles(pictures, scene, 10, x + 64, y - 3, 2, 2),
        tiles(pictures, scene, 10, x, y - 64, 2, 2),
    )  # fmt: skip
    compare(rom, replace(scene, effects=effects), (14, 25))


@pytest.mark.parametrize("world", [0, 2])
def test_changed_tiles_are_still_there_when_the_camera_comes_back(rom, world):
    x, y = (X, Y) if world == 0 else (400, 400)
    camera = CameraKey(0, x, y), CameraKey(70, x + 540, y), CameraKey(140, x, y)
    scene = replace(new_cutscene(x, y), world=world, length=160, camera=camera)
    pictures = CutscenePictures(with_scene(rom, scene))
    effects = (
        tiles(pictures, scene, 2, x // 16 - 3, y // 16 + 1, 3, 2, 5),
        # This one is not loaded yet when it changes.
        tiles(pictures, scene, 2, (x // 16 + 33) % 64 if world else x // 16 + 34, y // 16, 2, 3, 5),
    )
    compare(rom, replace(scene, effects=effects), (4, 60, 70, 80, 150))
