"""Battles: monsters, places, random battle lists and battles with their own rules."""

import random

import pytest
from test_data import entry

from ff4workshop.errors import DataError, WorkshopError
from ff4workshop.model.data_refs import AUTO, BATTLE, GROUP, MONSTER, SOLO, WORLD_GROUP, DataRef
from ff4workshop.services.data.battle_books import KINDS
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps

IMP, EAGLE, SWORDRAT, TRICKER = 0, 2, 7, 32
NOBODY = 0xFF
BATTLE_4 = DataRef(BATTLE, 4)


@pytest.fixture
def books(session) -> DataBooks:
    return DataBooks(Events(Maps(session)))


def pages(books):
    return [row.ref for kind in KINDS for row in books.rows((kind,))]


def test_nothing_is_changed_at_first(books):
    assert not [row for kind in KINDS for row in books.rows((kind,)) if row.changed]


def test_every_value_can_be_written_back(books, session):
    """Setting what is there already changes nothing."""
    for ref in pages(books)[::3]:
        for section in books.sections(ref):
            for one in section.entries:
                one.set(one.get())
    assert not session.changed_tables()


def test_monsters_of_a_battle(books, session):
    entry(books, BATTLE_4, "Second monster").set(EAGLE)
    counts = [e for e in books.sections(BATTLE_4)[0].entries if e.name == "How many"]
    counts[1].set(3)
    placed = books.fights.formations.placed(4)
    assert [one.monster for one in placed] == [IMP] * 3 + [EAGLE] * 3
    assert len({(one.column, one.row) for one in placed}) == 6
    assert "Eagle" in books.fights.battles.name(4)
    assert DataRef(BATTLE, 4) in [
        u.data for u in books.uses(DataRef(MONSTER, EAGLE))["In these battles"]
    ]
    books.restore(BATTLE_4)
    assert build_rom(session) == bytes(session.rom.data)


def test_at_most_eight(books):
    set_monsters = books.fights.battles.set_monsters
    set_monsters(4, [IMP, EAGLE, SWORDRAT], [3, 3, 2])
    counts = [e for e in books.sections(BATTLE_4)[0].entries if e.name == "How many"]
    assert [count.most for count in counts] == [3, 3, 2]


def test_equal_monsters_are_put_together(books):
    """The game adds them to the first ones, so their places come before those of the others."""
    books.fights.battles.set_monsters(4, [IMP, EAGLE, IMP], [1, 1, 1])
    assert [one.monster for one in books.fights.formations.placed(4)] == [IMP, IMP, EAGLE]


def test_bosses_do_not_fit_together(books):
    """The game has memory for a certain number of tiles."""
    bosses = [i for i in range(224) if books.fights.pictures.looks(i).boss is not None][:3]
    before = books.fights.formations.placed(4)
    with pytest.raises(DataError):
        books.fights.battles.set_monsters(4, bosses, [1, 1, 1])
    assert books.fights.formations.placed(4) == before


def test_moving_a_monster(books, session):
    formation = next(s for s in books.sections(BATTLE_4) if s.shape == "formation").data
    others = [formation.formations.placed(i) for i in range(5, 200)]
    formation.move(1, 5, 9)
    assert (formation.placed[1].column, formation.placed[1].row) == (5, 9)
    formation.move(1, 99, 99)
    last = formation.limits(formation.placed[1].monster)
    assert (formation.placed[1].column, formation.placed[1].row) == last
    assert [formation.formations.placed(i) for i in range(5, 200)] == others
    session.undo()
    session.undo()
    assert not session.changed_tables()


@pytest.mark.parametrize("seed", range(4))
def test_random_formations(books, session, seed):
    """Whatever is changed, no other battle changes, and everything can be restored."""
    dice, formations = random.Random(seed), books.fights.formations
    expected = [formations.placed(i) for i in range(512)]
    changed = set()
    for _ in range(80):
        battle = dice.randrange(512)
        monsters = [dice.randrange(160), dice.choice((NOBODY, dice.randrange(160))), NOBODY]
        counts = [dice.randint(1, 3), dice.randint(1, 3) if monsters[1] != NOBODY else 0, 0]
        try:
            with session.step("Change battle"):
                books.fights.battles.set_monsters(battle, monsters, counts)
                for one in formations.placed(battle):
                    if not one.fixed:
                        formations.move(battle, one.slot, dice.randrange(24), dice.randrange(18))
        except WorkshopError:
            continue
        expected[battle] = formations.placed(battle)
        changed.add(battle)
    assert len(changed) > 20
    assert [formations.placed(i) for i in range(512)] == expected
    build_rom(session)
    for battle in changed:
        books.restore(DataRef(BATTLE, battle))
    assert build_rom(session) == bytes(session.rom.data)


def test_lists_in_the_code_are_full(books):
    with pytest.raises(DataError, match="room for 7"):
        entry(books, BATTLE_4, "No music after winning").set(1)
    entry(books, DataRef(BATTLE, 438), "No music after winning").set(0)
    entry(books, BATTLE_4, "No music after winning").set(1)
    assert books.is_changed(BATTLE_4) and books.is_changed(DataRef(BATTLE, 438))
    books.restore(BATTLE_4)
    books.restore(DataRef(BATTLE, 438))
    assert not books.fights._session.changed_tables()


def test_random_battle_lists(books, session):
    ref = DataRef(GROUP, 3)
    entry(books, ref, "Battle 1 (17%)").set(4)
    assert books.fights.encounters.group(ref)[0] == 4
    where = [use.data for use in books.uses(BATTLE_4).get("Random battles", ())]
    assert ref in where
    high = DataRef(WORLD_GROUP, 8)
    assert books.fights.encounters.group(high)[0] == 314
    books.restore(ref)
    assert not session.changed_tables()


def test_a_monster_that_moves_keeps_its_script(books):
    """The Tricker is only on the moon. In an earlier battle, it needs its steps there too."""
    moon = books.fights.behaviours.cases(TRICKER, "turn", True)
    entry(books, BATTLE_4, "Second monster").set(TRICKER)
    assert books.fights.places.lists(TRICKER) == {False, True}
    here = books.fights.behaviours.cases(TRICKER, "turn", False)
    assert [(c.conditions, c.steps) for c in here] == [(c.conditions, c.steps) for c in moon]


def test_battles_that_run_by_themselves(books, session):
    ref = DataRef(AUTO, 0)
    marked = lambda i: bool(session.entries("battleProperties")[i][6] & 0x20)  # noqa: E731
    entry(books, ref, "Battle").set(4)
    assert marked(4) and not marked(235)
    with pytest.raises(DataError, match="not enough room"):
        entry(books, ref, "Step 2").set(0xC0)
    with pytest.raises(DataError, match="already"):
        entry(books, ref, "Battle").set(245)
    assert len(books.sections(DataRef(AUTO, 6))) == 3
    books.restore(ref)
    assert build_rom(session) == bytes(session.rom.data)


def test_battles_with_part_of_the_party(books, session):
    ref = DataRef(SOLO, 3)
    entry(books, ref, "Who fights").set(2)
    entry(books, ref, "Battle").set(4)
    assert "Kain" in books.fights.name(ref)
    assert [e.name for e in books.sections(DataRef(SOLO, 12))[0].entries] == ["Battle"]
    books.restore(ref)
    assert not session.changed_tables()


def test_test_battles_use_a_map_that_has_them(books):
    from ff4workshop.services.testing import Testing

    events = books.fights.places._events
    testing = Testing(events.maps, events)
    assert testing.battle_map(404, 0) in range(0x15A, 0x17F)
    assert testing.battle_map(5, 0) == 108
