"""Rooms from scratch, loaded and walked through by the game's own code."""

import pytest
from field_screen import Room
from test_objects_game import KAIPO, step_on, things

from ff4workshop.model.maps import Door
from ff4workshop.project.session import Session
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.story import load_points
from ff4workshop.services.testing import Options, Testing

MAIN_LOOP, LAYER_READY = 0x0080AF, 0x00FC32
LAYER_AT, ROW = 0x15C71, 256
FLOOR = 1


def shown_layer(cpu) -> bytes:
    return bytes(cpu.ram[LAYER_AT + ROW * y + x] for y in range(32) for x in range(32))


def loaded(session, maps, number, x, y):
    """The room as the game shows it, and the layers that it unpacked for it."""
    point = next(p for p in load_points() if p.name == "Baron as a Paladin")
    cpu = Room(Testing(maps, Events(maps)).on_tile(Options(point=point), number, x, y))
    layers = []
    cpu.hooks[LAYER_READY] = lambda cpu: layers.append(shown_layer(cpu))
    cpu.go(frozenset([MAIN_LOOP]), 20_000_000)
    return cpu, [*layers[1:], shown_layer(cpu)]


@pytest.mark.parametrize("large", [False, True])
@pytest.mark.parametrize(("number", "graphics"), [(27, 5), (297, 12), (351, 9)])
def test_an_empty_room_loads(rom, number, graphics, large):
    edits = [["empty", number, graphics], ["paint", number, 0, FLOOR, 6, 6, 8, 6]]
    maps = sample(Session.new(rom, "Test"), [["expand"], *edits] if large else edits)
    room = maps.get(number)
    _, layers = loaded(maps.session, maps, number, 9, 9)
    assert room.layer1 in layers and room.layer2 in layers


def test_the_way_in_and_out(rom):
    edits = [
        ["expand"], ["empty", 27, 5], ["paint", 27, 0, FLOOR, 6, 6, 8, 6],
        ["paint", KAIPO, 0, 112, 8, 25, 1, 1],
        ["door", KAIPO, 8, 25, [27, 9, 10], "up", [9, 11]],
    ]  # fmt: skip
    maps = sample(Session.new(rom, "Test"), edits)
    built = build_rom(maps.session)
    assert step_on(built, KAIPO, 8, 25) == ([], (27, 9, 10))
    back = things(maps, 27, Door)[0]
    assert step_on(built, 27, back.x, back.y) == ([], (KAIPO, 8, 26))
