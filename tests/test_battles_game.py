"""Edited monsters and battles, in the game's own battle code.

The battle is run without its pictures and sound up to where it waits for the player. Then the
game is asked what each monster does next.
"""

import pytest
from cpu import Cpu
from test_data_game import check_of

from ff4workshop.model.data_refs import MONSTER, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.script_cases import Case, Condition
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.story import load_points
from ff4workshop.services.test_sheet import build
from ff4workshop.services.testing import Options, Testing

# Sound, battle graphics, and waiting for a song.
_SKIPPED = (0x048000, 0x048004, 0x028003, 0x13FF12)
_BATTLE_CODE = 0x18000
BATTLE_MAIN = bytes.fromhex("adac16aabf")
"""The start of the battle's main loop."""
GET_ATTACK = bytes.fromhex("38a5d2e9058d1c36")
"""Six bytes into the routine that chooses what a monster does. (GetMonsterAttack)"""
FIRST_MONSTER, NOBODY = 5, 1
TURN, CASE = 0x361D, 0x35BE
COUNTS = 0x29CA
"""How many of each of the three monsters are left. (AICond_04)"""


@pytest.fixture(scope="module")
def testing(rom) -> Testing:
    maps = Maps(Session.new(rom, "Test"))
    return Testing(maps, Events(maps))


class Battle:
    def __init__(self, rom: bytes) -> None:
        self.cpu = cpu = Cpu(rom)
        for address in _SKIPPED:
            cpu.hooks[address] = lambda cpu: cpu._rtl("-", 0)
        self._get_attack = self._find(rom, GET_ATTACK) - 6
        cpu.run(self._find(rom, BATTLE_MAIN))
        self.ram = cpu.ram

    @staticmethod
    def _find(rom: bytes, code: bytes) -> int:
        at = rom.index(code, _BATTLE_CODE)
        return at // 0x8000 << 16 | 0x8000 | at % 0x8000

    def there(self, first: int, last: int) -> list[int]:
        return [slot for slot in range(first, last) if self.ram[0x3540 + slot] != NOBODY]

    @property
    def party(self) -> list[int]:
        """Their numbers, from 1."""
        return [self.ram[0x2000 + slot * 0x80] & 0x1F for slot in self.there(0, 5)]

    @property
    def monsters(self) -> list[int]:
        return self.there(FIRST_MONSTER, 13)

    def hp(self, slot: int) -> int:
        at = 0x2007 + slot * 0x80
        return self.ram[at] | self.ram[at + 1] << 8

    def set_hp(self, slot: int, hp: int) -> None:
        at = 0x2007 + slot * 0x80
        self.ram[at : at + 2] = hp.to_bytes(2, "little")

    def turn(self, slot: int) -> tuple[int, bytes]:
        """The case and the steps that a monster chooses for its next turn."""
        self.ram[0xD2] = slot
        self.ram[0xA6:0xA8] = (slot * 0x80).to_bytes(2, "little")
        self.cpu.call(self._get_attack)
        steps = bytes(self.ram[TURN : TURN + 60])
        ends = [steps.index(end) for end in (0xFE, 0xFF) if end in steps]
        return self.ram[CASE], steps[: min(ends)]


def played(testing, name: str) -> Battle:
    return Battle(build(testing, check_of(testing, f"m12/{name}")))


def test_values_of_a_monster(testing):
    battle = played(testing, "stats")
    assert [battle.hp(slot) for slot in battle.monsters] == [100] * 3


def test_weak_and_strong(testing):
    battle = played(testing, "weak")
    monster = 0x2000 + FIRST_MONSTER * 0x80
    assert (battle.ram[monster + 0x20], battle.ram[monster + 0x25]) != (0, 0)
    assert battle.hp(FIRST_MONSTER) == 3000


def test_eight_monsters(testing):
    battle = played(testing, "formation")
    assert [battle.hp(slot) for slot in battle.monsters] == [6] * 3 + [18] * 3 + [30] * 2
    assert bytes(battle.ram[0x29A5:0x29AD]).hex() == "03080d63686df3fc"


def test_special_rules(testing):
    battle = played(testing, "special")
    assert battle.ram[0x38E5] == 0xC5


def test_a_new_script(testing):
    battle = played(testing, "script")
    say, fire = bytes.fromhex("f100e1"), b"\x1d"
    assert [battle.turn(5)[1] for _ in range(3)] == [say, fire, say]
    battle.set_hp(5, 150)
    assert battle.turn(5) == (1, bytes.fromhex("f10192"))
    battle.set_hp(5, 151)
    assert battle.turn(5) == (2, say)


def test_a_monster_leaves(testing):
    """Not only what it wants to do, but the whole turn in the game's code."""
    battle = played(testing, "script")
    battle.set_hp(5, 150)
    left, gains = 0x29CD, slice(0x3585, 0x3588)
    battle.cpu.run(lambda cpu: cpu.ram[left] == 0)
    assert battle.ram[5 * 0x80 + 0x2003] & 0x80
    assert bytes(battle.ram[gains]) == bytes(3)


def test_the_list_for_the_moon(testing):
    battle = played(testing, "moon")
    assert battle.ram[0x38EF]
    assert battle.turn(5)[1] == bytes.fromhex("f100f91611")


def test_a_battle_that_runs_by_itself(testing):
    battle = played(testing, "auto")
    assert battle.ram[0x388B]
    assert bytes(battle.ram[0x388C:0x3891]) == bytes((0xC0, 0, 0, 31, 0xFF))


def test_a_battle_for_one(testing):
    assert played(testing, "solo").party == [2]


# What the disassembly's labels say differently


def scripted(rom, battle: int, monster: int, condition: str, hp: int = 0) -> Battle:
    """A battle in which a monster casts Fire1 if a condition is true, and fights otherwise."""
    maps = Maps(Session.new(rom, "Test"))
    testing = Testing(maps, events := Events(maps))
    fights = DataBooks(events).fights
    cases = [Case((Condition(bytes.fromhex(condition), hp),), b"\x1d"), Case((), b"\xc0")]
    fights.behaviours.save(monster, "turn", cases)
    return Battle(testing.battle(Options(load_points()[-1]), battle))


SWORDRAT, IMP = 7, 0


@pytest.mark.parametrize(
    "condition, fits",
    [
        ("04000000", True),  # Imps are there.
        ("04000001", False),  # Basilisks are there.
        ("04000101", True),  # Basilisks are gone or were not there.
        ("04000100", False),
        ("03120000", True),  # Edge is there.
        ("03010000", False),  # The Dark Knight is there.
        ("03010100", True),
        ("05000400", False),  # Battle 1024.
        ("05000004", True),  # Battle 4.
        ("06000000", False),  # Only its kind is left.
        ("0b000000", False),  # It is the last monster.
    ],
)
def test_conditions(rom, condition, fits):
    battle = scripted(rom, 4, SWORDRAT, condition)
    rat = battle.monsters[-1]
    assert battle.turn(rat) == ((0, b"\x1d") if fits else (1, b"\xc0"))


def test_monsters_that_are_gone(rom):
    battle = scripted(rom, 4, SWORDRAT, "04000100")
    rat = battle.monsters[-1]
    assert battle.turn(rat)[1] == b"\xc0"
    battle.ram[COUNTS] = 0
    assert battle.turn(rat)[1] == b"\x1d"


def test_moved_tables(rom):
    """In the 2 MB ROM the scripts are elsewhere, and the game's code has to find them."""
    session = Session.new(rom, "Test")
    session.set_expanded(True)
    maps = Maps(session)
    testing = Testing(maps, events := Events(maps))
    books = DataBooks(events)
    long = [Case((), bytes.fromhex("1dfe") * 25 + b"\x1d")]
    books.fights.behaviours.save(IMP, "turn", long)
    hp = next(e for e in books.sections(DataRef(MONSTER, IMP))[1].entries if e.name == "HP")
    hp.set(500)
    battle = Battle(testing.battle(Options(load_points()[-1]), 4))
    assert battle.hp(5) == 500
    assert [battle.turn(5)[1] for _ in range(3)] == [b"\x1d"] * 3
