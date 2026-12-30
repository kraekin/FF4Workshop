"""The test sheet for the last gaps, played in the game's own code."""

import pytest
from cpu import Cpu
from test_battles_game import Battle
from test_testing import MAIN_LOOP, RUN_EVENT

from ff4workshop.model.data_refs import MEMBER, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import open_scene
from ff4workshop.services.test_sheet import build, load_sheets
from ff4workshop.services.testing import Testing

CECIL, SWITCHES = 0x1000, 0x1280
UP, LEFT = 0x08, 0x02
DO_ATTACK, PALOM, ROD = 0x03AD67, 1, 7
VEHICLE, X = 0x1704, 0x1706


@pytest.fixture(scope="module")
def testing(rom) -> Testing:
    maps = Maps(Session.new(rom, "Test"))
    return Testing(maps, Events(maps))


def built(testing, name: str) -> bytes:
    checks = [check for sheet in load_sheets(testing) for check in sheet.checks]
    return build(testing, next(check for check in checks if check.id == f"gaps/{name}"))


class Player(Cpu):
    """Holds a direction. A is pressed again and again with tap_a."""

    held = 0

    def read(self, address: int) -> int:
        if address & 0xFFFF == 0x4219 and address >> 16 not in (0x7E, 0x7F):
            return self.held
        return super().read(address)


def started(rom: bytes) -> Player:
    cpu = Player(rom)
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    cpu.run(MAIN_LOOP, limit=20_000_000)
    return cpu


def word(cpu, at: int) -> int:
    return cpu.ram[at] | cpu.ram[at + 1] << 8


def test_the_paladin(testing):
    cpu = started(built(testing, "paladin"))
    before = bytes(cpu.ram[CECIL : CECIL + 0x40])
    cpu.held = UP
    cpu.run(lambda cpu: cpu.ram[CECIL] & 0x1F == 11, limit=5_000_000)
    cpu.held = 0
    cpu.run(lambda cpu: word(cpu, CECIL + 7) == word(cpu, CECIL + 9), limit=5_000_000)
    after = bytes(cpu.ram[CECIL : CECIL + 0x40])
    assert after[2] == before[2] >= 10 and after[1] & 0x0F == 9
    assert after[9:11] == before[9:11] and after[0x0F:0x14] == before[0x0F:0x14]


def test_the_floor(testing):
    cpu = started(built(testing, "floor"))
    before = word(cpu, CECIL + 7)
    cpu.held = LEFT
    cpu.run(lambda cpu: word(cpu, CECIL + 7) != before, limit=5_000_000)
    assert before > 300 and word(cpu, CECIL + 7) == before - 300


def test_in_the_air(testing):
    """It happens once, right after the start, and not when the Enterprise flies on."""
    cpu = started(built(testing, "flying"))
    ran = []
    cpu.hooks[RUN_EVENT] = lambda cpu: ran.append(cpu.where())
    assert not cpu.ram[SWITCHES + 25] & 1
    cpu.tap_a = True
    cpu.run(lambda cpu: cpu.ram[VEHICLE] == 4, limit=10_000_000)
    cpu.tap_a = False
    cpu.run(lambda cpu: cpu.ram[SWITCHES + 25] & 1, limit=10_000_000)
    cpu.held, start = LEFT, cpu.ram[X]
    cpu.run(lambda cpu: cpu.ram[X] == start - 6 & 0xFF, limit=5_000_000)
    assert len(ran) == 1
    assert cpu.ram[VEHICLE] == 4


def test_the_attack(testing):
    """Palom uses the Rod that he holds. Its entry in the list of the battle leads to attack 72."""
    battle = Battle(built(testing, "attack"))
    cpu, ram = battle.cpu, battle.ram
    cpu.run(DO_ATTACK)
    hand = ram.index(bytes((ROD, 1, 72)), 0x321A, 0x3600) - 1
    ram[0xD2] = PALOM
    at = 0x2000 + PALOM * 0x80
    ram[at + 0x51 : at + 0x57] = bytes((1, ROD, 0x80, 0)) + hand.to_bytes(2, "little")
    cpu.run(lambda cpu: battle.hp(5) < 3000)
    assert battle.hp(5) < 2700


def test_party_colours(rom):
    """The game has them in a list by class. A character on a map with that look changes too."""
    maps = Maps(Session.new(rom, "Test"))
    books = DataBooks(Events(maps))
    kain = DataRef(MEMBER, 1)
    sections = {section.title: section for section in books.sections(kain)}
    looks = sections["On maps"]
    assert "Kain (2nd Time), Kain (3rd Time)" in looks.note
    number = next(
        n for n in maps.numbers[:256] if maps.is_used(n) and any(
            npc.sprite == 1 and npc.visible_at_start for npc in maps.characters(n))
    )  # fmt: skip
    scene = open_scene(maps, maps.get(number))
    before = {image.npc.index: image.pixels for image in scene.sprites}
    looks.entries[0].set(3)
    assert not scene.is_current()
    scene.show_objects(maps.get(number))
    after = {image.npc.index: image.pixels for image in scene.sprites}
    changed = [n for n in maps.characters(number) if before.get(n.index) != after.get(n.index)]
    assert changed and {npc.sprite for npc in changed} == {1}
    assert books.is_changed(DataRef(MEMBER, 14)) and not books.is_changed(DataRef(MEMBER, 0))
    assert not any("On maps" == s.title for s in books.sections(DataRef(MEMBER, 20)))
