"""Where a cutscene begins and how it ends, in the game's own code: on every kind of map."""

from dataclasses import replace

import pytest
from cutscene_game import begin, moments, on_screen, play, with_scene
from drawn_screen import drawn
from original_game import Shot

from ff4workshop.model.cutscene import (
    ROOM,
    WHOLE,
    Actor,
    CameraKey,
    Cutscene,
    Effect,
    End,
    Key,
    Kind,
    Start,
)
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.originals import original
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps
from ff4workshop.services.sample_cutscenes import _SCENES
from ff4workshop.services.testing import Options, Testing

CONTROL = frozenset([0x80AF])
BATTLE_MAIN = bytes.fromhex("adac16aabf")
"""The start of the battle's main loop."""
VILLAGE, BARON = 1, 0
WORLD, PLACE, MAP = 0x1700, 0x1706, 0x1702
LENGTH = 40
AIRSHIP, PARTY = 1, 31


def scene(world: int, **more) -> Cutscene:
    x, y = (8, 16) if world == ROOM else (102, 158)
    kind, shadow = (PARTY, 0) if world == ROOM else (AIRSHIP, 16)
    one = Actor(kind, 4, (Key(0, 200, 40), Key(LENGTH - 1, 100, 40)), WHOLE, shadow=shadow)
    effects = Effect(Kind.FLASH, 10, 2), Effect(Kind.SHAKE, 12, 10)
    return Cutscene(
        LENGTH, (CameraKey(0, x * 16, y * 16),), world, actors=(one,), effects=effects,
        room=VILLAGE if world == ROOM else 0, start=Start.HERE, **more,
    )  # fmt: skip


def played(rom, cutscene: Cutscene, first=None):
    """The game when the player can walk again, and a moment later."""
    maps = Maps(Session.new(rom, "Test"))
    maps.session.set_expanded(True)
    book = CutsceneBook(Events(maps))
    number = book.new(cutscene)
    testing = Testing(maps, book.events)
    options = Options(next(p for p in testing.story.points if p.name == "Baron as a Paladin"))
    cpu = begin(testing.cutscene(options, number, BARON))
    if first:
        first(cpu)
    cpu.step()
    assert cpu.go(CONTROL, 60_000_000), cpu.where()
    cpu.tap_a = False
    for _ in range(40):
        cpu.go(frozenset(), cpu.NMI_EVERY)
    return cpu


@pytest.mark.parametrize("end", End)
@pytest.mark.parametrize("world", [ROOM, 0])
def test_the_game_goes_on(rom, world, end):
    """After the dark ends, the test goes on to Baron, as an event would."""
    cpu = played(rom, scene(world, end=end))
    assert cpu.ram[0x680] == 15 and not cpu.io[0x2100] & 0x80
    if end in (End.DARK, End.BLACK):
        assert (cpu.ram[WORLD], cpu.ram[MAP]) == (3, BARON)
    elif world == ROOM:
        assert (cpu.ram[WORLD], cpu.ram[MAP]) == (3, VILLAGE)
        assert tuple(cpu.ram[PLACE : PLACE + 2]) == (8, 16)
    else:
        assert cpu.ram[WORLD] == world
        assert tuple(cpu.ram[PLACE : PLACE + 2]) == (102, 158)


def _fight(cpu) -> None:
    """Win the battle that comes next, with the game's own code for battles."""
    main = bytes(cpu.rom).index(BATTLE_MAIN, 0x18000)
    # Its pictures are left out, as they take minutes here.
    for skipped in (0x028003, 0x13FF12):
        cpu.hooks[skipped] = lambda cpu: cpu._rtl("-", 0)
    cpu.step()
    assert cpu.go(frozenset([main // 0x8000 << 16 | 0x8000 | main % 0x8000]), 60_000_000)
    for slot in range(5, 13):
        if cpu.ram[0x3540 + slot] != 1:
            cpu.ram[0x2007 + slot * 0x80 : 0x2009 + slot * 0x80] = bytes(2)
    # But what they leave behind has to be cleaned up.
    cpu.vram[:], cpu.colours[:] = b"\xaa" * len(cpu.vram), b"\x55" * len(cpu.colours)
    for register in (0x2101, 0x2105, 0x2107, 0x2108, 0x210B, 0x212C):
        cpu.io[register] ^= 0x33
    cpu.tap_a = True


def _map(cpu) -> list:
    """The finished picture without objects and characters, which walk around."""
    cpu.sprites[:] = b"\xf0" * 512 + bytes(len(cpu.sprites) - 512)
    return [pixel for row in drawn(cpu)[1:] for pixel in row]


def _unlike(one, two) -> int:
    return sum(a != b for a, b in zip(_map(one), _map(two), strict=True))


@pytest.mark.parametrize("world", [ROOM, 0])
def test_a_map_is_there_again_after_a_real_battle(rom, world):
    """The cutscene of the sheet and one on a world map. Nothing of the battle or of the effects is
    left. What the game leaves in parts of the memory that nobody sees does not matter."""
    plain = played(rom, scene(world, end=End.STAY))
    fight = _SCENES["village"]() if world == ROOM else scene(world, end=End.STAY, battle=0)
    after = played(rom, fight, first=_fight)
    assert after.ram[0x680] == 15 and after.ram[0x6E3] == 0
    assert after.colours == plain.colours
    for register in (0x2101, 0x2105, *range(0x2107, 0x210A), 0x210B, 0x212C, 0x2130, 0x2131):
        assert after.io[register] == plain.io[register], hex(register)
    assert tuple(after.ram[WORLD : PLACE + 2]) == tuple(plain.ram[WORLD : PLACE + 2])
    # The graphics of the party.
    assert after.vram[0x8000:0x8400] == plain.vram[0x8000:0x8400]
    # The water of a world moves on.
    assert _unlike(after, plain) < (60 if world == ROOM else 3000)


def _middle(cutscene: Cutscene, rom, first=None):
    """The game in the middle of a cutscene that a new game begins with."""
    cpu = play(bytes(build_rom(with_scene(rom, cutscene))))
    if first:
        first(cpu)
    for time in moments(cpu):
        if time >= 50:
            break
    cpu.go(frozenset(), 2 * cpu.NMI_EVERY)
    return cpu


def test_the_camera_can_move_after_a_real_battle(rom):
    """It gets to parts of the map that were not on the screen when the battle ended."""
    plain = replace(scene(0, end=End.STAY), length=60)
    x, y = plain.camera[0].x, plain.camera[0].y
    plain = replace(plain, camera=(CameraKey(0, x, y), CameraKey(40, x + 100, y + 60)))
    fight = replace(plain, battle=0)
    assert _unlike(_middle(plain, rom), _middle(fight, rom, _fight)) < 3000


def test_the_party_is_there_right_after_a_map_is_loaded(rom):
    """The cutscene comes before the game has drawn anybody on this map."""
    one = replace(scene(ROOM, end=End.STAY), length=60, actors=(), effects=())
    places = [(x, y) for x, y, *_ in on_screen(_middle(one, rom).ram)]
    assert (112, 109) in places and (120, 117) in places


@pytest.mark.parametrize("number", [3, 17, 38, 54])
def test_the_party_has_its_colours_again(rom, number):
    """Also if objects with other colours were there until the end."""
    plain = played(rom, scene(0, end=End.STAY))
    shown = original(number)
    assert shown.end is End.STAY and not shown.is_room
    after = played(rom, shown)
    party = slice(256, 256 + 4 * 32)
    assert after.colours[party] == plain.colours[party]


def test_the_ship_of_the_sheet_stays(rom):
    """The last screen shows it where the game then draws it."""
    cpu = played(rom, _SCENES["landing"]())
    assert tuple(cpu.ram[PLACE : PLACE + 2]) == (100, 160)
    assert tuple(cpu.ram[0x171C:0x1720]) == (1, 102, 160, 0)
    ship = [(x, y) for x, y, look in Shot(cpu).parts if look & 0xFF >= 0x80]
    assert min(ship) == (144, 112)
