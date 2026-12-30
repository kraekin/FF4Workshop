"""Who joins with what, checked with the game's own code."""

import random

import pytest
from cpu import Cpu
from test_cutscene_settings import other_values
from test_data import entry

from ff4workshop.model.data_refs import MEMBER, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.setting_list import SETTINGS, values_of
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.joining import JOINS, LEAVES, lowest_level
from ff4workshop.services.data.member_lists import GROWTH, MEMBERS
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.game_state import BASE, SIZE, GameState
from ff4workshop.services.maps import Maps

JOIN, LEAVE, EVENT_DONE = 0x00E576, 0x00E6AF, 0x00E0D3
SLOTS, SLOT = 10, 0x40
"""Five in the party, and right after them the five places for those who have left."""
DARK_KNIGHT, KAIN, RYDIA, TELLAH, ROSA = 0, 1, 2, 3, 5
PALADIN, TELLAH_AGAIN, KAIN_AGAIN, ADULT, KAIN_LAST = 10, 11, 14, 16, 19
FROM, WEAPON_MARK = 0x80, 0x20
STORY = (
    "+0 +1 -1 +2 +5 +3 -3 +4 +6 -5 -2 -4 -6 +7 +8 +9 -0 +10 -9 +11 -7 -8 +13 +12 -11 +14 +15 "
    "-13 +16 -12 +17 -14 +18 -18 +19"
)
"""Who joins and leaves in the original, in this order."""
STEPS = {JOIN: 0xE7, LEAVE: 0xE8}


@pytest.fixture
def session(rom) -> Session:
    return Session.new(rom, "Test")


@pytest.fixture
def books(session) -> DataBooks:
    return DataBooks(Events(Maps(session)))


def play(rom: bytes, ram: bytes, routine: int, who: int) -> bytes:
    """Run the step of an event where somebody joins or leaves."""
    cpu = Cpu(rom)
    cpu.e, cpu.p, cpu.a = False, 0x20, 0
    cpu.ram[BASE : BASE + SIZE] = ram
    cpu.ram[0x09D5], cpu.ram[0x09D6] = STEPS[routine], who + 1
    cpu.x, cpu.pb, cpu.pc = 0, 0, routine
    cpu.d = 0x600
    cpu.run(EVENT_DONE, limit=200_000)
    return bytes(cpu.ram[BASE : BASE + SIZE])


def part(ram: bytes, slot: int) -> bytes:
    """What an event gives someone. The totals in the middle are counted from it."""
    data = ram[slot * SLOT : (slot + 1) * SLOT]
    return data[:0x14] + data[0x2D:0x37] + data[0x37:0x40]


def unlike(one: bytes, other: bytes) -> list[tuple[int, int]]:
    """The slots and places of the bytes that differ.

    The game adds a mark for some weapons to the class, which the editor leaves to the game.
    """
    return [
        (slot, at)
        for slot, (a, b) in enumerate(zip(parts(one), parts(other), strict=True))
        for at in range(max(len(a), len(b)))
        if a[at : at + 1] != b[at : at + 1]
        and not (at == 1 and a and b and a[1] & ~WEAPON_MARK == b[1] & ~WEAPON_MARK)
    ]


def parts(ram: bytes) -> list[bytes]:
    """Only whether someone is there matters, not what is left of those who are gone."""
    found = [part(ram, slot) for slot in range(SLOTS)]
    return [data if data[0] & 0x1F else b"" for data in found]


def choose(books, who: int, name: str, value: int) -> None:
    entry(books, DataRef(MEMBER, who), name).set(value)


def someone(state: GameState, slot: int, level: int, seed: int) -> None:
    """Give someone in the party other values, as if they had been in many battles."""
    chance, at = random.Random(seed), slot * SLOT
    state.data[at + 2] = level
    state.data[at + 7 : at + 0x14] = chance.randbytes(13)
    state.data[at + 0x2F : at + 0x37] = chance.randbytes(8)
    state.data[at + 0x37 : at + 0x3A] = chance.randbytes(3)
    state.data[at + 1] |= chance.choice((0, 0x80))


def test_the_story_stays_as_it_was(rom, session, books):
    """With one harmless change the new code runs. Everybody else still joins as before."""
    choose(books, KAIN_LAST, "After leaving", 0)
    built = build_rom(session)
    assert built != build_rom(Session.new(rom, "Test"))
    original = GameState(Session.new(rom, "Test"))
    state = GameState(session)
    for turn, step in enumerate(STORY.split()):
        who, joins = int(step[1:]), step[0] == "+"
        before = bytes(state.data)
        assert unlike(before, bytes(original.data)) == [], step
        for there in (original, state):
            (there.join if joins else there.leave)(who + 1)
        routine = JOIN if joins else LEAVE
        games = [play(data, before, routine, who) for data in (bytes(rom.data), built)]
        assert parts(games[0]) == parts(games[1]), step
        assert unlike(games[0], bytes(state.data)) == [], step
        if joins:
            slot = state.party.index(who + 1)
            for there in (original, state):
                someone(there, slot, 60, turn)


def grown(books, who: int, place: int, level: int) -> GameState:
    """Somebody who has fought for a while, and has left the party for one of the places."""
    choose(books, who, "After leaving", place)
    state = GameState(books.session)
    state.join(who + 1)
    someone(state, 0, level, who)
    state.leave(who + 1)
    return state


def joined(books, state: GameState, who: int) -> bytes:
    """Someone joins, in the game and in the editor."""
    ram = play(build_rom(books.session), bytes(state.data), JOIN, who)
    state.join(who + 1)
    assert unlike(ram, bytes(state.data)) == []
    return part(ram, 0)


def test_the_paladin_keeps_the_level_of_the_dark_knight(books):
    choose(books, DARK_KNIGHT, "After leaving", 1)
    choose(books, PALADIN, "Level and stats", FROM | 1)
    state = grown(books, DARK_KNIGHT, 1, 42)
    kept = bytes(state.data[6 * SLOT : 7 * SLOT])
    found = joined(books, state, PALADIN)
    record = books.session.entries("CharProp")[9]
    assert found[0] == record[0] & 0xE0 | PALADIN + 1
    assert found[1] & 0x0F == record[1] and found[1] & 0x80 == kept[1] & 0x80
    assert found[2] == 42 and found[0x0F:0x14] == kept[0x0F:0x14]
    assert found[7:9] == found[9:11] == kept[9:11] and found[11:13] == found[13:15] == kept[13:15]
    gear = books.session.entries("CharInitEquip")[PALADIN]
    assert found[0x14 + 3 : 0x14 + 10] == gear
    assert parts(bytes(state.data))[6] == b""


@pytest.mark.parametrize("who, level", [(KAIN_AGAIN, 9), (KAIN_AGAIN, None), (TELLAH_AGAIN, 19)])
def test_the_starting_stats_are_there_if_nobody_fits(books, who, level):
    """Rydia can have a level for which the others have no growth. A place can be empty too."""
    choose(books, RYDIA, "After leaving", 4)
    choose(books, who, "Level and stats", FROM | 4)
    if level is None:
        # The place is the original one of Rydia, so this needs another change.
        state = GameState(books.session)
    else:
        state = grown(books, RYDIA, 4, level)
    found = joined(books, state, who)
    first = {KAIN_AGAIN: KAIN, TELLAH_AGAIN: TELLAH}[who]
    record = books.session.entries("CharProp")[first]
    assert found[1:0x14] == record[1:0x14] and found[0] & 0x1F == who + 1
    gear = books.session.entries("CharInitEquip")[who]
    assert found[0x17:0x1E] == (bytes(7) if who == TELLAH_AGAIN else gear)


@pytest.mark.parametrize("who", [w for w in range(MEMBERS) if GROWTH[w] is not None])
def test_everybody_can_join_with_the_stats_of_someone_else(books, who):
    """They are still themselves: their own number, class and commands, and the look of it."""
    choose(books, ROSA, "After leaving", 2)
    ref = DataRef(MEMBER, who)
    if (FROM | 2) != entry(books, ref, "Level and stats").get():
        choose(books, who, "Level and stats", FROM | 2)
    found = joined(books, grown(books, ROSA, 2, 63), who)
    assert found[0] & 0x1F == who + 1 and found[1] & 0x0F == books.members.job(who)
    assert found[2] == 63


@pytest.mark.parametrize("larger", [False, True])
def test_there_is_room_beside_the_cutscenes(books, session, larger):
    """Some settings of cutscenes have code in the same empty end of bank $00."""
    session.set_expanded(larger)
    values = values_of(session)
    for setting in SETTINGS:
        values[setting.key] = other_values(setting)[-1]
    choose(books, KAIN_LAST, "After leaving", 0)
    changed = build_rom(session)
    assert changed[0x7D60:0x7E54] == build_rom(alone(session.rom))[0x7D60:0x7E54]


def alone(rom) -> Session:
    session = Session.new(rom, "Test")
    choose(DataBooks(Events(Maps(session))), KAIN_LAST, "After leaving", 0)
    return session


def test_the_page(books, session):
    adult = DataRef(MEMBER, ADULT)
    names = dict(entry(books, adult, "Level and stats").choices)
    assert names[2] == "Starting stats"
    assert names[FROM | 4] == "Place 5: Rydia (1st Time)" and len(names) == 6
    choose(books, ADULT, "Level and stats", 2)
    assert "the same" in books.sections(adult)[0].note.lower() and books.is_changed(adult)
    choose(books, RYDIA, "After leaving", 0x80)
    assert FROM | 4 not in dict(entry(books, adult, "Level and stats").choices)
    books.restore(adult)
    assert "nobody" in dict(entry(books, adult, "Level and stats").choices)[FROM | 4]
    books.restore(DataRef(MEMBER, RYDIA))
    assert not session.is_dirty
    for who in range(MEMBERS):
        titles = [e.name for s in books.sections(DataRef(MEMBER, who)) for e in s.entries]
        assert ("After leaving" in titles) == (who not in (18, 20))
    assert [len(session.entries(key)) for key in (JOINS, LEAVES)] == [21, 20]
    assert lowest_level(session, TELLAH) == 20
