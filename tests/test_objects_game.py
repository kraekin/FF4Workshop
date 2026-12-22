"""Edited chests, doors, events and characters, checked with the game's own code."""

import pytest
from test_expansion import ready
from test_testing import boot

from ff4workshop.model.maps import Chest, Door, EventTrigger, Npc
from ff4workshop.project.session import Session
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.testing import Options, Testing

NEXT_CHESTS, FIRST_CHEST = 0x0711, 0x0FE7
STEP, NPC_TALK, FIND_CHEST, FOUND_CHEST = 0x009A17, 0x00F03F, 0x0096B5, 0x009742
RUN_TRIGGER, RUN_EVENT, SOUND = 0x00EFA5, 0x00DF63, 0x008B7B
RANDOM_BATTLE = 0x008A35
KAIPO, ROOM, CAVE = 2, 27, 108
EDITS = {
    "room": [
        ["expand"], ["room", ROOM, 14], ["paint", KAIPO, 0, 112, 8, 25, 1, 1],
        ["door", KAIPO, 8, 25, [ROOM, 9, 9], "up", [9, 10]],
        ["chest", ROOM, 1, 5, {"item": 207}], ["npc", ROOM, 5, 6, 25, "26", None],
        ["event", ROOM, 3, 4, "7D"], ["chest", CAVE, 13, 20, {"gp": 2000}],
        ["chest", CAVE, 14, 19, {"item": 208, "guard": 3}], ["battles", CAVE, 40, 1],
        ["delete", KAIPO, "npc", 1], ["delete", CAVE, "chest", 0],
    ],
}  # fmt: skip


@pytest.fixture(scope="module")
def maps(rom) -> Maps:
    return sample(Session.new(rom, "Test"), EDITS["room"])


@pytest.fixture(scope="module")
def built(maps) -> bytes:
    return build_rom(maps.session)


def things(maps, number, kind):
    return [item for item in maps.get(number).objects if isinstance(item, kind)]


def on_map(cpu, number):
    cpu.ram[0x1701], cpu.ram[0x1702] = number >> 8, number & 0xFF


def step_on(built, number, x, y):
    """Step on a tile. Return the event scripts that ran, and where the party is then."""
    cpu, scripts = ready(built), []
    cpu.hooks[RUN_TRIGGER] = lambda cpu: (scripts.append(cpu.a & 0xFF), cpu._rts("-", 0))
    for routine in (0x9021, 0x8B2B):
        cpu.hooks[routine] = lambda cpu: cpu._rts("-", 0)
    cpu.ram[0x6A2] = 0x80
    on_map(cpu, number)
    cpu.ram[0x1706], cpu.ram[0x1707] = x, y
    cpu.call(STEP)
    place = cpu.ram[0x1702] + (256 if cpu.ram[0x1701] else 0)
    return scripts, (place, cpu.ram[0x1706], cpu.ram[0x1707])


def test_doors_lead_both_ways(maps, built):
    assert step_on(built, KAIPO, 8, 25) == ([], (ROOM, 9, 9))
    back = things(maps, ROOM, Door)[0]
    scripts, place = step_on(built, ROOM, back.x, back.y)
    assert not scripts and place == (KAIPO, 8, 26)


def test_an_event_runs(maps, built):
    trigger = things(maps, ROOM, EventTrigger)[0]
    scripts, _ = step_on(built, ROOM, 3, 4)
    assert scripts == [trigger.script]
    cpu, events = ready(built), []
    cpu.hooks[RUN_EVENT] = lambda cpu: (events.append(cpu.a & 0xFF), cpu._rts("-", 0))
    cpu.a = trigger.script
    cpu.call(RUN_TRIGGER)
    assert events == [0x7D]


def test_a_new_character(maps, built):
    npc = things(maps, ROOM, Npc)[0]
    cpu, events = ready(built), []
    cpu.hooks[RUN_EVENT] = lambda cpu: (events.append(cpu.a & 0xFF), cpu._rts("-", 0))
    on_map(cpu, ROOM)
    cpu.a = npc.number
    cpu.call(NPC_TALK)
    assert events == [0x26]


@pytest.mark.parametrize("number", [KAIPO, ROOM, CAVE, 109, 0xA6])
def test_the_game_counts_chests_and_characters(maps, number):
    """Start on the map, and compare the game's memory with the editor."""
    testing = Testing(maps, Events(maps))
    game_map = maps.get(number)
    x, y = testing._somewhere_to_stand(game_map)
    cpu = boot(testing.on_tile(Options(testing.story.points[0]), number, x, y))
    chests, people = things(maps, number, Chest), things(maps, number, Npc)
    reserved = maps.session.entries("mapProperties")[number + 1][12]
    first = maps.session.entries("mapProperties")[number][12]
    assert cpu.ram[FIRST_CHEST] == first
    assert cpu.ram[NEXT_CHESTS] == (reserved - first) % 256 >= len(chests)
    assert cpu.ram[0x08FE] == len(people)


def test_every_chest_has_its_own_number(maps, built):
    """Look for every chest of the overworld side, as when the player presses A."""
    first = maps.session.entries("mapProperties")
    seen = set()
    for number in range(255):
        for item in things(maps, number, Chest):
            cpu = ready(built)
            cpu.hooks[SOUND] = lambda cpu: cpu._rts("-", 0)
            on_map(cpu, number)
            cpu.ram[FIRST_CHEST] = first[number][12]
            cpu.ram[NEXT_CHESTS] = (first[number + 1][12] - first[number][12]) % 256
            cpu.ram[0x60C], cpu.ram[0x60E] = item.x, item.y
            cpu.s = 0x2FD
            cpu.pb, cpu.pc = 0, FIND_CHEST
            cpu.run(FOUND_CHEST, limit=5_000)
            assert cpu.ram[0x608] == item.raw[4], (number, item)
            seen.add(cpu.ram[0x8FC])
    assert len(seen) == 242 + 3 - 1


def test_random_battles(maps, built):
    """Force a battle, which takes the last of the group's eight."""
    cpu = ready(built)
    cpu.hooks[0x008A97] = lambda cpu: cpu._rts("-", 0)  # The background
    on_map(cpu, CAVE)
    cpu.ram[0x6C0] = 1
    cpu.call(RANDOM_BATTLE)
    assert cpu.ram[0x1800] == maps.session.entries("battleGroup")[1][7]
    assert cpu.ram[0x685] == 1
