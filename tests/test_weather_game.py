"""Weather and the ways that the screen changes, run with the game's own code."""

from collections import Counter
from itertools import pairwise

import pytest
from field_screen import Room
from test_cutscene_places_game import _fight as fight
from test_events_game import ROOM, editor, make_editor, put, run_now, the
from test_staging_game import LEFT_PART, begin, screens

from ff4workshop.model.maps import EventTrigger
from ff4workshop.project.session import Session
from ff4workshop.services import extras
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.story import load_points
from ff4workshop.services.testing import Options, Testing
from ff4workshop.services.weather import FOG, RAIN, SNOW

__all__ = ["editor"]
MAIN_LOOP, NAMING, NMI = 0x0080AF, 0x018018, 0xFFEA
OVERWORLD, BARON, INN, MISTY_CAVE = 512, 0, 11, 108
PICTURES, LAYER_3 = slice(0xC000, 0xF000), slice(0xC000, 0xD000)
WINDOW = slice(13, 84)
NEXT_CHANGE = 0x1BC06
WEATHER, LAST_COLOURS = 0x1BC01, (13, 14, 15)
REGISTERS = (0x2105, 0x2107, 0x2108, 0x2109, 0x210B, 0x210C, 0x212C, 0x212D, 0x2130, 0x2131)
KINDS = (RAIN, SNOW, FOG)
UP, DOWN, LEFT, RIGHT = 8, 4, 2, 1
MENU = 0x40


class Player(Room):
    held = pressed = 0

    def read(self, address: int) -> int:
        if address >> 16 not in (0x7E, 0x7F):
            if address & 0xFFFF == 0x4219:
                return self.held
            if address & 0xFFFF == 0x4218:
                return self.pressed
        return super().read(address)

    def hold(self, button: int, count: int) -> None:
        self.held = button
        self.next_screen(count)
        self.held = 0

    def press(self, button: int) -> None:
        self.pressed = button
        self.next_screen(4)
        self.pressed = 0


def walk(rom, place, weather=(), changes=()) -> Player:
    """Start on a tile, with weather or ways to change on some maps."""
    session = Session.new(rom, "Test")
    session.set_expanded(True)
    for number, kind in weather:
        extras.set_weather(session, number, kind)
    for number, kind in changes:
        extras.set_change(session, number, kind)
    maps = Maps(session)
    cpu = Player(Testing(maps, Events(maps)).on_tile(Options(load_points()[16]), *place))
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    assert cpu.go(frozenset([MAIN_LOOP]), 20_000_000), cpu.where()
    return cpu


def finish(cpu) -> Room:
    for _ in screens(cpu):
        pass
    return cpu


def _light(cpu, colour: int) -> int:
    """The brightest part of a colour, up to 31."""
    word = cpu.colours[colour * 2] | cpu.colours[colour * 2 + 1] << 8
    return max(word >> part & 31 for part in (0, 5, 10))


def shown(cpu) -> dict[int, object]:
    return {low: cpu.at_start[low] for low in REGISTERS}


def changed(one, other) -> int:
    return sum(a != b for p, q in zip(one, other, strict=True) for a, b in zip(p, q, strict=True))


@pytest.fixture(scope="module")
def still(rom):
    return finish(begin(make_editor(rom), "E9 06 F2 C8 FF"))


@pytest.mark.parametrize("kind", KINDS)
def test_an_event_brings_weather_and_takes_it_away(editor, still, kind):
    cpu = begin(editor, f"FC 0B {kind:02X} E9 0A FC 0B 00 E9 01 F2 C8 FF")
    most = max(changed(now.draw(), still.draw()) for i, now in enumerate(screens(cpu)) if i == 70)
    assert most > (20_000 if kind == FOG else 300)
    assert shown(cpu) == shown(still)
    cpu.vram[0x2400:0x2600] = still.vram[0x2400:0x2600]
    assert cpu.draw() == still.draw()


@pytest.mark.parametrize("before", (0, *KINDS))
@pytest.mark.parametrize("kind", KINDS)
def test_no_flash_when_the_weather_changes(editor, before, kind):
    """The new weather never shows with the colours of the one before."""
    if before == kind:
        return
    cpu = begin(editor, f"FC 0B {before:02X} E9 04 FC 0B {kind:02X} E9 0A F2 C8 FF")
    seen = []
    for now in screens(cpu):
        if now.ram[WEATHER] == kind and now.at_start[0x2109] == 0x68:
            seen.append(max(_light(now, colour) for colour in LAST_COLOURS))
    assert len(seen) > 30
    if kind == FOG:
        assert all(0 <= new - old <= 1 for old, new in pairwise(seen)) and seen[0] <= 1
        assert seen[-1] == 7
    else:
        assert len(set(seen)) == 1


def test_fog_of_a_map_is_there_at_once(rom):
    cpu = walk(rom, (BARON, 20, 27), [(BARON, SNOW), (INN, FOG)])
    cpu.held = UP
    seen = []
    for _ in range(200):
        cpu.next_screen()
        if cpu.ram[WEATHER] == FOG and cpu.at_start[0x2109] == 0x68:
            cpu.held = 0
            if not 1 <= cpu.at_start[0x2100] <= 15:
                continue
            seen.append(max(_light(cpu, colour) for colour in LAST_COLOURS))
    assert set(seen) == {7}


@pytest.mark.parametrize("kind", KINDS)
def test_a_window_looks_as_usual(editor, kind):
    """All of it, with its lower edge, and the weather goes on below it."""
    own = begin(editor, f"FC 0B {kind:02X} E9 0A F0 02 F2 C8 FF")
    plain = begin(make_editor(editor.session.rom), "E9 0A F0 02 F2 C8 FF")
    pictures = []
    for cpu in (own, plain):
        for _ in range(400):
            cpu.next_screen()
            if cpu.ram[0x6DF] == 8:
                break
        cpu.next_screen(3)
        pictures.append([row[8:248] for row in cpu.draw()])
    assert pictures[0][WINDOW] == pictures[1][WINDOW]
    assert pictures[0][86:92] == pictures[1][86:92]
    assert changed(pictures[0][94:], pictures[1][94:]) > 100


@pytest.mark.parametrize("kind", KINDS)
def test_weather_comes_back_after_a_menu(editor, kind):
    """A menu leaves other things in the picture memory."""
    cpu = begin(editor, f"FC 0B {kind:02X} E9 01 D9 E9 0A F2 C8 FF")
    pictures = []

    def menu(cpu):
        pictures.append(bytes(cpu.vram[PICTURES]))
        cpu.vram[PICTURES] = bytes(0x3000)
        cpu._rtl("-", 0)

    cpu.hooks[NAMING] = menu
    finish(cpu)
    assert any(pictures[0][:0x1000])
    assert cpu.vram[LAYER_3] == pictures[0][:0x1000]
    assert cpu.at_start[0x2109] == 0x68


@pytest.mark.parametrize("kind", KINDS)
def test_weather_comes_back_after_a_battle(editor, kind):
    cpu = begin(editor, f"FC 0B {kind:02X} E9 01 EC 00 E9 0A F2 C8 FF")
    plain = finish(begin(make_editor(editor.session.rom), f"FC 0B {kind:02X} E9 0A F2 C8 FF"))
    fight(cpu)
    for _ in screens(cpu, 4000):
        cpu.tap_a = cpu.ram[0x1700] != 3 or not cpu.at_start[0x2109] == 0x68
    assert shown(cpu) == shown(plain)
    assert cpu.vram[LAYER_3] == plain.vram[LAYER_3]
    assert cpu.at_start[0x2100] == 15


@pytest.mark.parametrize("kind", KINDS)
def test_a_town_with_weather(rom, kind):
    """The party walks into it from the world map, and out again."""
    cpu, plain = (
        walk(rom, (OVERWORLD, 99, 157), weather) for weather in ([(BARON, kind)], [(BARON + 1, 1)])
    )
    outside = shown(cpu)
    for each in (cpu, plain):
        each.next_screen(5)
        each.hold(RIGHT, 20)
        each.next_screen(120)
    assert cpu.ram[0x1702] == BARON and cpu.ram[0x1700] == 3
    assert cpu.at_start[0x2109] == 0x68 and plain.at_start[0x2109] != 0x68
    title = [each.draw()[24:47] for each in (cpu, plain)]
    assert [r[32:224] for r in title[0]] == [r[32:224] for r in title[1]]
    for each in (cpu, plain):
        each.hold(DOWN, 60)
        each.next_screen(140)
    assert cpu.ram[0x1700] == plain.ram[0x1700] == 0
    assert shown(cpu) == shown(plain)
    assert outside.keys() == shown(cpu).keys()


@pytest.mark.parametrize("inside", (0, RAIN, FOG))
@pytest.mark.parametrize("kind", KINDS)
def test_through_a_door(rom, kind, inside):
    """Nothing of the weather outside is left in a house."""
    rooms = [
        walk(rom, (BARON, 20, 27), [(BARON, outside), (INN, inside), (INN + 1, RAIN)])
        for outside in (kind, 0)
    ]
    for each in rooms:
        each.hold(UP, 20)
        each.next_screen(200)
        assert each.ram[0x1702] == INN and each.at_start[0x2100] == 15
    assert shown(rooms[0]) == shown(rooms[1])
    assert rooms[0].vram[PICTURES] == rooms[1].vram[PICTURES] or not inside


def test_fog_leaves_a_map_with_its_own_mist_alone(rom):
    cpu, plain = (
        walk(rom, (MISTY_CAVE, 16, 16), [(number, FOG)]) for number in (MISTY_CAVE, BARON)
    )
    for each in (cpu, plain):
        each.next_screen(60)
    assert cpu.draw() == plain.draw()


@pytest.mark.parametrize("kind", KINDS)
def test_the_game_is_not_slower(rom, kind):
    """In a town with many people, the game still finishes its work for every picture."""
    places = []
    for weather in ([(BARON, kind)], [(BARON + 1, kind)]):
        cpu, seen = walk(rom, (BARON, 16, 20), weather), Counter()
        cpu.next_screen(60)
        cpu.hooks[MAIN_LOOP] = lambda cpu, seen=seen: seen.update(["turn"])
        interrupt = cpu._interrupt

        def count(vector, seen=seen, interrupt=interrupt):
            seen.update(["picture"] if vector == NMI else [])
            interrupt(vector)

        cpu._interrupt = count
        cpu.hold(LEFT, 60)
        cpu.hold(UP, 60)
        # The first picture can begin in the middle of a turn.
        assert seen["turn"] >= seen["picture"] - 1 > 100
        places.append(bytes(cpu.ram[0x1706:0x1708]))
    assert places[0] == places[1] != bytes((16, 20))


def lights(cpu) -> list[tuple[int, int]]:
    """How bright and how coarse each screen is, and whether it is wiped."""
    seen = []
    for now in screens(cpu):
        value = now.io[0x2100]
        seen.append((-1 if value & 0x80 else value, now.io[0x2106] >> 4, now.ram[0x6D9]))
    return seen


@pytest.mark.parametrize("kind", range(4))
def test_going_elsewhere(editor, kind):
    """With a step before it, and only once."""
    cpu = begin(editor, f"FC 0C {kind:02X} FE 01 10 14 00 E9 01 FE 02 10 14 00 E9 01 F2 C8 FF")
    seen = lights(cpu)
    dark = next(i for i, (light, _, _) in enumerate(seen) if light < 0 or not light)
    wiped = [i for i, (_, _, wipe) in enumerate(seen) if wipe]
    assert bool(wiped) and (wiped[0] < 5) == (kind == 0)
    first = seen[: wiped[0] if kind else 70]
    coarse, bright = max(c for _, c, _ in first), {light for light, _, _ in first}
    assert (coarse == 15) == (kind in (0, 2))
    assert (len(bright & set(range(1, 15))) == 14) == (kind in (1, 2))
    assert (dark <= 3) == (kind in (0, 3))
    assert (cpu.ram[0x1702], cpu.at_start[0x2100], cpu.at_start[0x2106] >> 4) == (2, 15, 0)


@pytest.mark.parametrize("kind", range(1, 4))
def test_a_map_decides_how_it_appears(rom, kind):
    """The same through a door, and back to the world map as usual."""
    cpu = walk(rom, (OVERWORLD, 99, 157), changes=[(BARON, kind)])
    wiped = []
    for button, count in ((RIGHT, 150), (DOWN, 200)):
        cpu.held, found = button, False
        for turn in range(count):
            if turn == 60:
                cpu.held = 0
            cpu.next_screen()
            found |= bool(cpu.ram[0x6D9])
        wiped.append(found)
    assert wiped == [False, True]
    assert cpu.ram[0x1700] == 0 and cpu.at_start[0x2100] == 15


def test_only_projects_with_extras_have_the_code(rom):
    session = Session.new(rom, "Test")
    session.set_expanded(True)
    assert not extras.extra_bytes(session)
    extras.set_weather(session, ROOM, RAIN)
    assert extras.extra_bytes(session)
    extras.set_weather(session, ROOM, 0)
    assert not extras.extra_bytes(session)


def test_a_door_after_an_event_changes_as_usual(editor):
    """The event has chosen another change, but goes nowhere."""
    put(editor, the(editor, EventTrigger), "FC 0C 02 F2 C8 FF")
    assert run_now(editor).ram[NEXT_CHANGE] == 0


@pytest.mark.parametrize("kind", KINDS)
def test_the_party_is_there_after_a_tent(editor, kind):
    """While the weather is loaded again, which takes some screens."""
    cpu = begin(editor, f"E9 02 FC 0B {kind:02X} E9 04 FD 05 E9 04 F2 C8 FF")
    hidden = [now.sprites[LEFT_PART * 4 + 1] >= 0xF0 for now in screens(cpu)]
    assert hidden[30:].count(True) <= 3
