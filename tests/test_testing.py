"""Test starts: story points, saves, and the boot patch run in the processor simulator."""

import pytest
from cpu import Cpu

from ff4workshop.errors import DataError
from ff4workshop.model.maps import EventTrigger, Npc
from ff4workshop.rom.checksum import has_valid_checksum
from ff4workshop.services.events import Events
from ff4workshop.services.game_state import SIZE, GameState
from ff4workshop.services.maps import Maps
from ff4workshop.services.saves import checksum, read_saves, state_from
from ff4workshop.services.story import chosen_clause, load_points
from ff4workshop.services.testing import Options, Testing, prepare

MAIN_LOOP = 0x0080AF
RUN_EVENT = 0x00DF63
BATTLE = 0x038000
AUTOMATIC = {0x10, 0x42, 0x83, 0x66, 0x8B}
"""Events that a cutscene starts, not something on a map."""


@pytest.fixture(scope="module")
def session(rom):
    from ff4workshop.project.session import Session

    return Session.new(rom, "Test")


@pytest.fixture(scope="module")
def testing(session) -> Testing:
    maps = Maps(session)
    return Testing(maps, Events(maps))


def boot(rom: bytes) -> Cpu:
    """Run from power-on until the player is in control."""
    cpu = Cpu(rom)
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    cpu.run(MAIN_LOOP)
    return cpu


def where(cpu: Cpu) -> tuple[int, int, int]:
    return cpu.ram[0x1702] + (256 if cpu.ram[0x1701] else 0), cpu.ram[0x1706], cpu.ram[0x1707]


# Story points


def test_story_events_happen_in_a_possible_order(testing):
    maps, story = testing._maps, testing.story
    events = testing._events
    state = GameState.new_game(testing._session)
    state.join(1)
    done = 0
    for point in story.points:
        steps = [*point.events[done:], point.before]
        done = len(point.events)
        for number, event in steps:
            game_map = maps.get(number)
            if event not in AUTOMATIC:
                ready = [
                    script
                    for script in events.on_map(game_map)
                    if (clause := chosen_clause(state, script)) and clause.event == event
                ]
                assert ready, f"{point.name}: event {event:02X} cannot happen on map {number}"
                assert any(
                    isinstance(script.source, EventTrigger) or state.npc_shown(script.source.number)
                    for script in ready
                ), f"{point.name}: nobody is there for event {event:02X}"
            if (number, event) != point.before:
                story.run(state, event, game_map)


def test_story_parties(testing):
    parties = {
        point.name: [who for who in testing.story.state_at(point).party if who]
        for point in load_points()
    }
    assert parties["Mist Cave"] == [1, 2]
    assert parties["Milon"] == [1, 8, 9, 10]
    assert parties["Final battle"] == [11, 17, 20, 16, 18]


def test_levels_and_items(testing):
    point = next(p for p in load_points() if p.name == "Baron as a Paladin")
    state = testing.story.state_at(point)
    assert all(level >= point.level for level in state.levels())
    before = state.items.get(0xCE, 0)
    state.give_item(0xCE)
    assert state.items[0xCE] == before + 1
    state.give_item(0x54)
    assert state.items[0x54] == 10


# Saves


def test_reading_a_save(testing, tmp_path):
    state = testing.story.state_at(load_points()[0])
    state.place(44, 8, 9)
    slot = bytearray(state.data)
    slot[0x7FC:0x7FE] = checksum(slot).to_bytes(2, "little")
    path = tmp_path / "game.srm"
    path.write_bytes(bytes(SIZE) + bytes(slot) + bytes(SIZE * 2))
    (save,) = read_saves(path)
    assert save.name == "Slot 2"
    loaded = state_from(testing._session, save)
    assert (loaded.map, loaded.position) == (44, (8, 9))
    slot[0x10] ^= 1
    path.write_bytes(bytes(slot) + bytes(SIZE * 3))
    with pytest.raises(DataError):
        read_saves(path)


def test_save_checksum_matches_the_game(testing, rom):
    state = testing.story.state_at(load_points()[3])
    cpu = Cpu(rom.data)
    cpu.e, cpu.p = False, 0x20
    cpu.db, cpu.d = 0x7E, 0x0100
    cpu.ram[0x1000:0x1800] = state.data
    routine = rom.data.find(bytes.fromhex("854E0A654E")) + 0x8000 - 0x8000
    cpu.pb = 1
    cpu.call(0x010000 | 0x8000 | routine & 0x7FFF)
    assert cpu.x == checksum(bytes(state.data))


# The boot patch


def test_starts_on_the_chosen_tile(testing):
    rom = testing.on_tile(Options(load_points()[10]), 0, 10, 20)
    assert len(rom) == 0x200000
    assert has_valid_checksum(rom)
    cpu = boot(rom)
    assert where(cpu) == (0, 10, 20)
    # Keep going for a moment. The player must stay there.
    for _ in range(3):
        cpu.step()
        cpu.run(MAIN_LOOP)
    assert where(cpu) == (0, 10, 20)
    assert cpu.s == 0x2FF


def test_starts_on_an_underground_map(testing):
    cpu = boot(testing.on_tile(Options(load_points()[-1]), 265, 8, 8))
    assert where(cpu) == (265, 8, 8)
    assert cpu.ram[0x172E] >= 0xFB


def test_runs_an_event_and_comes_back(testing):
    maps, events = testing._maps, testing._events
    game_map = maps.get(329)
    script, clause = testing.story.find(329, 0xF7)
    cpu = Cpu(testing.script(Options(load_points()[16]), 329, script, clause, run=True))
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    cpu.run(RUN_EVENT)
    assert cpu.a & 0xFF == 0xF7
    assert events.on_map(game_map)
    before = cpu.ram[0x1280:0x12A0]
    cpu.tap_a = True
    cpu.run(MAIN_LOOP, limit=6_000_000)
    assert cpu.ram[0x1280:0x12A0] != before
    assert cpu.ram[0x17FB] == 1
    assert cpu.s == 0x2FF


@pytest.mark.parametrize("battle", (0xDE, 0x1B5))
def test_starts_a_battle(testing, battle):
    cpu = Cpu(testing.battle(Options(load_points()[-1]), battle))
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    cpu.run(BATTLE)
    assert cpu.ram[0x1800] | (cpu.ram[0x1801] & 1) << 8 == battle


def test_every_script_can_be_prepared(testing):
    """Setting the switches must make the game choose the wanted clause."""
    state = testing.story.state_at(load_points()[5])
    unreachable = 0
    for number in range(testing._maps.count):
        for script in testing._events.on_map(testing._maps.get(number)):
            for clause in script.clauses:
                trial = state.copy()
                prepare(trial, script, clause)
                unreachable += chosen_clause(trial, script) != clause
    assert unreachable == 0


def test_events_that_ask_for_an_item_can_be_passed(testing):
    """The scene with Rosa asks for the SandRuby, which the story point does not have."""
    from ff4workshop.services.test_rom import _STATE

    sandruby = 0xF0
    point = next(p for p in load_points() if p.name == "Antlion's Cave")
    assert sandruby not in testing.story.state_at(point).items
    script, clause = testing.story.find(18, 0x3A)
    rom = testing.script(Options(point), 18, script, clause, run=True)
    at = (_STATE >> 16) * 0x8000 + (_STATE & 0x7FFF)
    state = testing.story.state_at(point)
    state.data[:] = rom[at : at + SIZE]
    assert state.items[sandruby] == 1


def test_every_event_that_asks_for_an_item_gets_it(testing):
    state = testing.story.state_at(load_points()[0])
    asked = 0
    for number in range(testing._maps.count):
        for script in testing._events.on_map(testing._maps.get(number)):
            for clause in script.clauses:
                wanted = [
                    command.data[1]
                    for command in testing._events.commands(clause.event)
                    if command.key == "itemSelect"
                ]
                if wanted:
                    trial = state.copy()
                    testing._prepare(trial, script, clause)
                    assert all(trial.items.get(item) for item in wanted)
                    asked += 1
    assert asked > 10


def test_every_used_map_has_a_way_out(testing):
    routes, maps = testing._routes, testing._maps
    for number in range(maps.count):
        way = routes.way_out(number)
        assert way[0][0] >= 0xFB
        for (here, x, y), after in zip(way[1:], way[2:], strict=False):
            assert here < 0xFB and after
            assert any(
                (item.x, item.y) == (x, y)
                for half in (0, 256)
                if here + half < maps.count
                for item in maps.get(here + half).objects
            )


def test_standing_beside_a_character(testing):
    maps = testing._maps
    script, clause = testing.story.find(43, 0x12)
    assert isinstance(script.source, Npc)
    state = testing.story.state_at(load_points()[0])
    x, y, _ = testing._stand_beside(state, maps.get(43), script.source)
    assert abs(x - script.source.x) + abs(y - script.source.y) == 1


def test_sheet_tiles_can_be_stood_on(testing):
    from ff4workshop.services.sample_edits import sample
    from ff4workshop.services.test_sheet import load_sheets

    checks = [check for sheet in load_sheets(testing) for check in sheet.checks]
    assert len({check.id for check in checks}) == len(checks)
    for check in checks:
        if "tile" in check.start:
            number, x, y = check.start["tile"]
            maps = testing._maps
            if not maps.is_used(number):  # The edits make the room first.
                maps = sample(maps.session, check.start["edit"])
            game_map = maps.get(number)
            tile = maps.tile_flags(game_map.graphics)[game_map.layer1[game_map.grid.cell(x, y)]]
            assert tile.walkable and not tile.trigger, check.name
