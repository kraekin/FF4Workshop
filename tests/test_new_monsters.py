"""Monsters that the original game does not have, and monsters that look different."""

import pytest
from cpu import M
from test_battles_game import Battle
from test_monsters import behaviour, entry

from ff4workshop.errors import DataError, ExportError
from ff4workshop.model.data_refs import BATTLE, ITEM, MONSTER, DataRef
from ff4workshop.model.own_pictures import COUNT, own_picture, picture_place
from ff4workshop.project.session import Session
from ff4workshop.rom.space import OWN_PICTURE
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.monsters import COUNTERS, TURN
from ff4workshop.services.data.script_cases import Case, Condition
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom, fits, space_report
from ff4workshop.services.maps import Maps
from ff4workshop.services.monster_numbers import FIRST_NEW, monster_numbers
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.story import load_points
from ff4workshop.services.testing import Options, Testing
from ff4workshop.simulator.instructions import X

IMP, BIG = 0, 60
IMP_REF, NEW_REF = DataRef(MONSTER, IMP), DataRef(MONSTER, FIRST_NEW)
BATTLE_0 = DataRef(BATTLE, 0)


@pytest.fixture
def session(rom) -> Session:
    return Session.new(rom, "Test")


@pytest.fixture
def books(session) -> DataBooks:
    return DataBooks(Events(Maps(session)))


def played(session, books, battle: int = 0) -> Battle:
    session.set_expanded(True)
    testing = Testing(books.events.maps, books.events)
    return Battle(testing.battle(Options(load_points()[-1]), battle))


def go(cpu, start: int, end: int) -> None:
    """Run a part of a routine, with short registers and long indexes as everywhere here."""
    cpu.pb, cpu.pc = start >> 16, start & 0xFFFF
    cpu.p, cpu.a = cpu.p & ~X | M, cpu.a & 0xFF
    cpu.run(end)


# New monsters


def test_a_copy_does_and_has_the_same(books):
    fights = books.fights
    for like in range(0, 224, 9):
        number = fights.new.add(like)
        now, before = fights.monsters.parts(number), fights.monsters.parts(like)
        assert now == before
        for what in (TURN, COUNTERS):
            old, new = (
                [(c.conditions, c.steps) for c in fights.behaviours.cases(i, what, False)]
                if False in fights.places.lists(like)
                else [c.conditions for c in fights.behaviours.cases(i, what)]
                for i in (like, number)
            )
            assert new == old
        assert fights.pictures.get(number) == fights.pictures.get(like)


def test_only_with_the_larger_rom(session, books):
    books.fights.new.add(IMP)
    assert not fits(session) and fits(session, expanded=True)
    with pytest.raises(ExportError, match="New monsters need the expanded ROM"):
        build_rom(session)
    session.set_expanded(True)
    build_rom(session)


def test_other_edits_fit_in_the_original_size(session, books):
    """Each gives a monster data of its own, stored after everything else."""
    for monster in range(0, 224, 7):
        ref = DataRef(MONSTER, monster)
        entry(books, ref, "HP").set(100 + monster)
        entry(books, ref, "GP").set(monster)
        entry(books, ref, "Name").set("Monster")
    assert not [use for use in space_report(session) if use.name == "New monsters"]


def test_all_of_them(session, books):
    new = books.fights.new
    for i in range(31):
        assert not new.why_not_add()
        number = new.add(i * 7)
        # Each has something of its own in every list.
        ref = DataRef(MONSTER, number)
        entry(books, ref, "Often").set(20 + i)
        entry(books, ref, "Rarely").set(100 + i)
        entry(books, ref, "Lowest speed").set(1 + i)
        books.fights.behaviours.save(number, TURN, [Case((), bytes((0x1D, 0xFE, 0x20 + i)))])
    assert new.why_not_add()
    with pytest.raises(DataError):
        new.add(IMP)
    session.set_expanded(True)
    build_rom(session)
    for number in range(FIRST_NEW, 255):
        new.remove(number)
    session.set_expanded(False)
    assert build_rom(session) == bytes(session.rom.data)
    while session.undo_name:
        session.undo()
    assert not session.changed_tables()


def test_a_project_keeps_them(session, books, tmp_path):
    books.fights.new.add(IMP)
    entry(books, NEW_REF, "Name").set("Impostor")
    session.save(tmp_path / "new.ff4proj")
    again = Session.open(tmp_path / "new.ff4proj")
    assert again.edits() == session.edits()
    assert FIRST_NEW in monster_numbers(again)


def test_removing(books):
    new = books.fights.new
    assert new.why_not_remove(IMP)
    number = new.add(IMP)
    entry(books, BATTLE_0, "First monster").set(number)
    assert "1 battle." in new.why_not_remove(number)
    with pytest.raises(DataError):
        new.remove(number)
    entry(books, BATTLE_0, "First monster").set(IMP)
    new.remove(number)
    assert not books.session.changed_tables()
    assert number not in [row.ref.index for row in books.rows((MONSTER,))]


def test_the_original_stays_as_it_was(books):
    before = behaviour(books, IMP), books.fights.monsters.parts(IMP)
    books.fights.new.add(IMP)
    entry(books, NEW_REF, "Often").set(30)
    entry(books, NEW_REF, "HP").set(1234)
    books.fights.behaviours.save(FIRST_NEW, TURN, [Case((), b"\x1d")])
    assert (behaviour(books, IMP), books.fights.monsters.parts(IMP)) == before
    assert not books.is_changed(IMP_REF)
    uses = [use for found in books.uses(DataRef(ITEM, 30)).values() for use in found]
    assert any(use.data == NEW_REF for use in uses)


def test_doing_the_same_as_an_old_one(books):
    books.fights.new.add(IMP)
    entry(books, NEW_REF, "Does the same as").set(38)
    b = books.fights.behaviours
    for what in (TURN, COUNTERS):
        old, new = ([(c.conditions, c.steps) for c in b.cases(i, what)] for i in (38, FIRST_NEW))
        assert old == new
    entry(books, IMP_REF, "Does the same as").set(FIRST_NEW)
    assert [c.steps for c in b.cases(IMP, TURN)] == [c.steps for c in b.cases(38, TURN)]


def test_in_the_game(session, books):
    """The game's own code finds the values, scripts, speed, items and name of a new monster."""
    number = books.fights.new.add(IMP)
    entry(books, NEW_REF, "HP").set(4321)
    entry(books, NEW_REF, "Highest speed").set(77)
    entry(books, NEW_REF, "Lowest speed").set(77)
    entry(books, NEW_REF, "Often").set(0x33)
    entry(books, NEW_REF, "GP").set(500)
    entry(books, NEW_REF, "Experience").set(700)
    entry(books, NEW_REF, "Leaves an item").set(3)
    script = [
        Case((Condition(bytes.fromhex("01160000"), 200),), b"\x20"),
        Case((), bytes.fromhex("1dfe1e")),
    ]
    books.fights.behaviours.save(number, TURN, script)
    entry(books, BATTLE_0, "First monster").set(number)
    entry(books, BATTLE_0, "How many").set(2)
    battle = played(session, books)
    ram, first = battle.ram, battle.monsters[0]
    at = 0x2000 + first * 0x80
    assert len(battle.monsters) == 2
    assert battle.hp(first) == 4321
    assert ram[at + 0x15] == 77
    assert [battle.turn(first)[1] for _ in range(3)] == [b"\x1d", b"\x1e", b"\x1d"]
    battle.set_hp(first, 199)
    assert battle.turn(first)[1] == b"\x20"

    # Stealing takes the first item. (Cmd_17)
    ram[0xCF], ram[0x2773] = first, ram[at + 0x73]
    go(battle.cpu, 0x03E24D, 0x03E25A)
    assert battle.cpu.a & 0xFF == 0x33

    # Winning. (WinUpdate)
    ram[0x3585:0x3588] = bytes((2, 0, 0))
    go(battle.cpu, 0x03EC6D, 0x03ED6E)
    assert int.from_bytes(ram[0x3591:0x3594], "little") == 1400
    assert int.from_bytes(ram[0x3594:0x3597], "little") == 1000
    items = session.entries("monsterItems")[64 + (ram[at + 0x73] & 0x3F)]
    assert items[0] == 0x33 and ram[0x1804] in items and ram[0x1805] in items

    # Its name.
    battle.cpu.x = number * 8
    go(battle.cpu, 0x02A7E2, 0x02A7E6)
    assert battle.cpu.a & 0xFF == session.entries("monsterName")[number][0]


# Looks


def test_every_look_can_be_given(books):
    looks, pictures = books.fights.looks, books.fights.pictures
    books.fights.new.add(IMP)
    for other in range(1, 224, 5):
        looks.look_like(FIRST_NEW, other)
        assert pictures.get(FIRST_NEW) == pictures.get(other)


def test_looking_like_another_one_and_back(session, books):
    pictures = books.fights.pictures
    small, large = pictures.get(IMP), next(
        i for i in range(224) if books.fights.pictures.looks(i).tiles == 64
        and pictures.looks(i).boss is None and pictures.looks(i).character is None
    )  # fmt: skip
    entry(books, IMP_REF, "Looks like").set(large)
    assert pictures.get(IMP) == pictures.get(large) != small
    assert books.is_changed(IMP_REF)
    build_rom(session)
    for placed in books.fights.formations.placed(0):
        column, row = books.fights.formations.limits(IMP)
        assert placed.column <= column and placed.row <= row
    books.restore(IMP_REF)
    assert pictures.get(IMP) == small and not books.is_changed(IMP_REF)
    while session.undo_name:
        session.undo()
    assert not session.changed_tables()


def test_a_look_that_does_not_fit(books):
    """Battle 1 has other monsters with a picture that needs half of the memory."""
    boss = next(i for i in range(224) if books.fights.pictures.looks(i).tiles > 200)
    with pytest.raises(DataError, match="does not fit"):
        for monster in range(20):
            books.fights.looks.look_like(monster, boss)
    assert books.fights.pictures.looks(boss).boss is not None


def test_own_picture(session, books):
    looks, pictures = books.fights.looks, books.fights.pictures
    shared = next(
        i for i in range(224) if entry(books, DataRef(MONSTER, i), "Looks like").get() > 0
        and pictures.looks(i).boss is None and pictures.looks(i).character is None
    )  # fmt: skip
    ref = DataRef(MONSTER, shared)
    before = pictures.get(shared)
    entry(books, ref, "Looks like").set(-1)
    assert own_picture(looks.record(shared)) == 0
    assert pictures.get(shared) == before
    assert entry(books, ref, "Looks like").get() == -1
    # Drawing on it changes no other monster.
    book = PictureBook(books.events.maps, books.catalog)
    page = book.pages[books.picture(ref)]
    assert not book.also_shown(page.ref)
    entry(books, ref, "Colours in the picture").set(4)
    assert pictures.get(shared).pixels == before.pixels
    entry(books, ref, "Colours in the picture").set(3)
    size = entry(books, ref, "Size")
    start = size.get()
    size.set(8)
    assert (pictures.get(shared).width, pictures.get(shared).height) == (48, 96)
    size.set(start)
    session.set_expanded(True)
    rom = build_rom(session)
    place = picture_place(0).offset
    assert rom[place : place + OWN_PICTURE] == session.entries("monsterOwnGraphics")[0]
    books.restore(ref)
    assert not any(session.entries("monsterOwnGraphics"))


def test_the_game_finds_own_pictures(session, books):
    cpu = played(session, books).cpu
    for slot in range(COUNT):
        place = picture_place(slot)
        cpu.ram[4:6] = bytes((place.low, place.high))
        go(cpu, 0x029012, 0x029035)
        bank = cpu.ram[cpu.s + 1]
        assert (bank & 0x7F) * 0x8000 + (cpu.a & 0x7FFF) == place.offset
        cpu.pull()


def test_places_of_own_pictures():
    places = sorted(picture_place(i).offset for i in range(COUNT))
    assert all(b - a >= OWN_PICTURE for a, b in zip(places, places[1:], strict=False))
    assert len({(picture_place(i).low, picture_place(i).high) for i in range(COUNT)}) == COUNT


def test_own_colours(session, books):
    pictures = books.fights.pictures
    before = pictures.get(IMP)
    colours = entry(books, IMP_REF, "Colours")
    first = colours.get()
    colours.set(-1)
    now = entry(books, IMP_REF, "Colours").get()
    assert now != first and pictures.get(IMP) == before
    free = [name for number, name in colours.choices if name.endswith("free")]
    assert len(free) > 10
    data = session.entries("monsterPalette")
    session.set_entry("monsterPalette", now, bytes(16))
    assert session.entries("monsterPalette")[first] == data[first]
    books.restore(IMP_REF)
    assert not [key for key in session.changed_tables() if key != "monsterGraphicsProperties"]


def test_a_boss_in_other_colours(books):
    pictures = books.fights.pictures
    boss = next(i for i in range(224) if pictures.looks(i).boss is not None)
    before = pictures.get(boss)
    books.fights.new.add(boss)
    entry(books, NEW_REF, "Colours").set(5)
    assert pictures.get(boss) == before
    assert pictures.get(FIRST_NEW).pixels == before.pixels
    assert pictures.get(FIRST_NEW).colours != before.colours
    books.fights.new.remove(FIRST_NEW)
    assert not books.session.changed_tables()
