"""Monsters share scripts, pictures and places. A change to one, or getting the original of one
back, must not reach the others."""

import random
from itertools import permutations

import pytest
from test_data import entry
from test_monsters import IMP, IMP_REF, lines

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import BATTLE, MONSTER, DataRef
from ff4workshop.model.maps import Chest
from ff4workshop.services import records
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.monsters import COUNTERS, TURN
from ff4workshop.services.data.script_lines import STEP, Spot
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.object_editing import ObjectEditor, guard_battle
from ff4workshop.services.random_battles import RandomBattles

MOON_BATTLE, MOON_MAP = 384, 346
MIST, OCTOMAMM = 161, 162
BOTH = {False, True}
ODD = {220, 221, 225, 228, 232, 254, 423, 424, 425, 426, 433, 434}
"""Battles of the original game that share the memory in another way than the editor would."""


@pytest.fixture
def books(session) -> DataBooks:
    return DataBooks(Events(Maps(session)))


def does(books, monster: int) -> dict:
    """What a monster does in each list of attacks that it needs."""
    cases = books.fights.behaviours.cases
    return {
        (what, moon): [(c.conditions, c.steps) for c in cases(monster, what, moon)]
        for what in (TURN, COUNTERS)
        for moon in books.fights.places.lists(monster)
    }


def attacks(books, monster: int, moon: bool) -> list:
    return [does(books, monster)[what, moon] for what in (TURN, COUNTERS)]


def picture(books, monster: int) -> tuple:
    found = books.fights.pictures.get(monster)
    return found.width, found.height, found.pixels, found.colours


def fitting(books, battle: int) -> bool:
    record = books.session.entries("battleProperties")[battle]
    return books.fights.formations._fits(list(record[1:4]), record[0] & 7)


# Attacks


def test_a_shared_script_gets_attacks_for_the_moon(books, session):
    before = attacks(books, IMP, False)
    entry(books, IMP_REF, "List of attacks").set(3)
    assert attacks(books, IMP, True) == attacks(books, IMP, False) == before
    script = books.fights.monsters.script(IMP, TURN)
    others = [i for i in books.fights.behaviours.users()[script] if i != IMP]
    assert others, "it shares its script"
    # The one that shares it gets its original back, which it has already.
    entry(books, DataRef(MONSTER, others[0]), "HP").set(5)
    books.restore(DataRef(MONSTER, others[0]))
    assert attacks(books, IMP, True) == before
    books.restore(IMP_REF)
    assert build_rom(session) == bytes(session.rom.data)


def test_both_scripts_go_to_the_other_list(books):
    ref = DataRef(MONSTER, MIST)
    for what in (0, 1):
        lines(books, MIST, what).add_step(Spot(0, STEP, 0))
    before = attacks(books, MIST, False)
    entry(books, ref, "List of attacks").set(2)
    assert attacks(books, MIST, True) == before


def test_every_monster_can_have_both_lists(books, session):
    before = {i: does(books, i) for i in range(224)}
    for monster in range(0, 224, 9):
        ref = DataRef(MONSTER, monster)
        with session.step("Try"):
            entry(books, ref, "List of attacks").set(3)
            known = {what: before[monster][what, min(books.fights.places.found_lists(monster))]
                     for what in (TURN, COUNTERS)}  # fmt: skip
            now = does(books, monster)
            for (what, moon), cases in now.items():
                assert cases == before[monster].get((what, moon), known[what])
            for other in range(224):
                assert other == monster or does(books, other) == before[other]
        session.undo()


def test_attacks_follow_the_battles_of_a_map(books, session):
    """The list of a map is chosen beside the map, without the window for monsters."""
    fights = books.fights
    group = session.entries("battleGroup")[29][:8]
    monsters = {m for battle in group for m in fights.battles.monsters(battle + 256)}
    before = {i: does(books, i) for i in range(224)}
    steps = len(session._undo)
    battles = RandomBattles(books.events.maps)
    battles.set_group(MOON_MAP, 29)
    moved = [m for m in monsters if fights.places.lists(m) == BOTH]
    assert moved
    for monster in moved:
        assert attacks(books, monster, True) == attacks(books, monster, False)
    for monster, was in before.items():
        now = does(books, monster)
        assert all(now[key] == was[key] for key in was if key in now)
    assert len(session._undo) == steps + 1
    battles.set_group(MOON_MAP, session.original("mapBattle")[MOON_MAP][0])
    assert not session.changed_tables(), "going back leaves nothing behind"


def test_attacks_follow_a_chest(books, session):
    """What is changed for the moon is kept if the chest is cut out and put back."""
    maps = books.events.maps
    editor = ObjectEditor(maps, books.events, MapEditor(maps))
    monster, guard = next(
        (m, guard) for guard in range(32)
        for m in books.fights.battles.monsters(guard_battle(guard, True))
        if books.fights.places.lists(m) == {False}
    )  # fmt: skip
    chest = editor.add(MOON_MAP, Chest, 3, 3)
    before = attacks(books, monster, False)
    with_guard = records.refill(chest.raw, item=chest.item, guard=guard)
    editor.change(MOON_MAP, chest, with_guard)
    chest = maps.get(MOON_MAP).objects[chest.index]
    assert attacks(books, monster, True) == attacks(books, monster, False) == before
    lines(books, monster, 1).add_step(Spot(0, STEP, 0))
    own = attacks(books, monster, True)
    assert own != attacks(books, monster, False)
    editor.delete(MOON_MAP, chest)
    assert books.fights.places.lists(monster) == {False}
    chest = editor.add(MOON_MAP, Chest, 3, 3)
    editor.change(MOON_MAP, chest, with_guard)
    assert attacks(books, monster, True) == own
    assert attacks(books, monster, False) == before


def test_a_refused_change_says_why(books, session, monkeypatch):
    def full(*_):
        raise DataError("There is no room")

    monkeypatch.setattr(books.fights.scripts, "fill", full)
    with pytest.raises(DataError, match="second list"):
        RandomBattles(books.events.maps).set_group(MOON_MAP, 29)
    assert not session.changed_tables() and session.undo_name is None


# Pictures


def test_restoring_a_boss_whose_number_was_taken(books, session):
    entry(books, DataRef(MONSTER, OCTOMAMM), "Looks like").set(IMP)
    entry(books, DataRef(MONSTER, MIST), "Colours").set(5)
    before = picture(books, MIST)
    books.restore(DataRef(MONSTER, OCTOMAMM))
    assert picture(books, MIST) == before
    assert not books.is_changed(DataRef(MONSTER, OCTOMAMM))
    books.restore(DataRef(MONSTER, MIST))
    assert not session.changed_tables()


def test_restoring_a_boss_that_another_looks_like(books, session):
    first = {m: picture(books, m) for m in (MIST, OCTOMAMM)}
    entry(books, DataRef(MONSTER, OCTOMAMM), "Colours").set(5)
    entry(books, DataRef(MONSTER, 165), "Looks like").set(OCTOMAMM)
    before = picture(books, 165)
    books.restore(DataRef(MONSTER, OCTOMAMM))
    assert picture(books, OCTOMAMM) == first[OCTOMAMM] and picture(books, 165) == before
    books.restore(DataRef(MONSTER, 165))
    assert not session.changed_tables()


def test_own_colours_are_not_those_of_the_original(books, session):
    """The colours of a monster that looks like another one now are only lent to nobody."""
    looks = books.fights.looks
    users = looks._palette_users()
    monster = next(m for m in range(150) if len(users[looks.palette(m)]) == 1
                   and not looks.record(m)[0] & 0xC0)  # fmt: skip
    before = picture(books, monster)
    palettes = looks._palettes_of(monster)
    entry(books, DataRef(MONSTER, monster), "Looks like").set(IMP if monster != IMP else 1)
    entry(books, IMP_REF, "Colours").set(-1)
    own = looks.palette(IMP)
    assert own not in palettes
    session.set_entry("monsterPalette", own, bytes(len(session.entries("monsterPalette")[own])))
    books.restore(DataRef(MONSTER, monster))
    assert picture(books, monster) == before


# Battles


@pytest.mark.parametrize(("battle", "monster", "like"), [(374, 114, 177), (136, 97, 187)])
def test_restoring_a_battle_with_other_pictures(books, battle, monster, like):
    ref = DataRef(BATTLE, battle)
    entry(books, DataRef(MONSTER, monster), "Looks like").set(like)
    assert fitting(books, battle) and not books.is_changed(ref)
    placed = books.fights.formations.placed(battle)
    entry(books, ref, "How many").set(3 if entry(books, ref, "How many").get() != 3 else 2)
    assert books.is_changed(ref)
    books.restore(ref)
    assert fitting(books, battle) and not books.is_changed(ref)
    assert books.fights.formations.placed(battle) == placed


@pytest.mark.parametrize("seed", range(3))
def test_random_changes_stay_where_they_are(books, session, seed):
    rng, battles = random.Random(seed), RandomBattles(books.events.maps)
    session.set_expanded(True)
    maps = [n for n in books.events.maps.numbers
            if n < 384 and books.events.maps.is_used(n) and battles.rate(n)]  # fmt: skip
    chosen = rng.sample(range(224), 12)
    looks = {m: picture(books, m) for m in range(224)}
    acts = {m: does(books, m) for m in range(224)}
    done = 0
    for _ in range(45):
        monster, other = rng.choice(chosen), rng.choice(chosen)
        ref = DataRef(MONSTER, monster)
        what = rng.randrange(8)
        mine: set[int] = {monster}
        try:
            if what == 0:
                entry(books, ref, "Looks like").set(other)
            elif what == 1:
                entry(books, ref, "Colours").set(rng.choice((-1, rng.randrange(200))))
            elif what == 2:
                entry(books, ref, "List of attacks").set(rng.randrange(4))
            elif what == 3:
                entry(books, ref, "Does the same as").set(other)
            elif what == 4:
                lines(books, monster, 0).add_step(Spot(0, STEP, 0))
            elif what == 5:
                mine = set()
                battles.set_group(rng.choice(maps), rng.randrange(180))
            elif what == 6:
                mine = set()
                battle = rng.randrange(512)
                books.restore(DataRef(BATTLE, battle)) if rng.random() < 0.5 else entry(
                    books, DataRef(BATTLE, battle), "First monster"
                ).set(monster)
            else:
                books.restore(ref)
        except DataError:
            pass
        else:
            done += 1
        for m in range(224):
            now = picture(books, m), does(books, m)
            if m not in mine:
                assert now[0] == looks[m], (what, monster, m)
                before = acts[m]
                for key, cases in now[1].items():
                    known = before[key] if key in before else before[key[0], not key[1]]
                    assert cases == known, (what, monster, m, key)
            looks[m], acts[m] = now
    assert done > 25
    for battle in range(512):
        assert fitting(books, battle) or battle in ODD, battle
    for battle in range(512):
        books.restore(DataRef(BATTLE, battle)) if books.is_changed(
            DataRef(BATTLE, battle)
        ) else None
    for m in range(224):
        if books.is_changed(DataRef(MONSTER, m)):
            books.restore(DataRef(MONSTER, m))
    for n in maps:
        first = session.original("mapBattle")[n]
        if session.entries("mapBattle")[n] != first:
            battles.set_group(n, first[0])
    for m in range(224):
        assert not books.is_changed(DataRef(MONSTER, m)), m
    assert not session.changed_tables()


def test_attacks_for_the_moon_are_not_those_of_others(books, session):
    """Marion leaves changed attacks behind. Sorcerer has one of the same numbers."""
    marion, sorcerer = 70, 98
    battles = RandomBattles(books.events.maps)
    battles.set_group(MOON_MAP, 0)
    lines(books, marion, 1).add_step(Spot(0, STEP, 0))
    battles.set_group(MOON_MAP, session.original("mapBattle")[MOON_MAP][0])
    usual = attacks(books, sorcerer, False)
    entry(books, DataRef(MONSTER, sorcerer), "List of attacks").set(3)
    assert attacks(books, sorcerer, True) == attacks(books, sorcerer, False) == usual


def test_restoring_a_monster_that_is_new_on_the_moon(books, session):
    """The original has something of others in the second list. It is not for this monster."""
    session.set_expanded(True)
    RandomBattles(books.events.maps).set_group(MOON_MAP, 20)
    there = [m for m in range(224) if books.fights.places.lists(m) == {False, True}]
    assert 126 in there
    for monster in there:
        ref, usual = DataRef(MONSTER, monster), attacks(books, monster, False)
        assert not books.is_changed(ref), "only the map was changed"
        entry(books, ref, "Level").set(3)
        books.restore(ref)
        assert attacks(books, monster, True) == attacks(books, monster, False) == usual
    books.restore(IMP_REF)


@pytest.mark.parametrize("order", list(permutations((MIST, 162, 165))))
def test_pictures_that_only_scripts_show_are_not_given_away(books, session, order):
    """D.Mist changes into picture 1. Without its script, that looks as if it were free."""
    entry(books, DataRef(MONSTER, MIST), "Does the same as").set(IMP)
    entry(books, DataRef(MONSTER, 193), "Colours").set(5)
    entry(books, DataRef(MONSTER, 162), "Colours").set(5)
    entry(books, DataRef(MONSTER, 165), "Looks like").set(162)
    for monster in (*order, 193):
        books.restore(DataRef(MONSTER, monster))
    assert not session.changed_tables()


def test_a_battle_that_no_map_has(books):
    """This monster is only on the moon, and what the usual list has there is of others."""
    monster = 148
    before = attacks(books, monster, True)
    entry(books, DataRef(BATTLE, 487), "First monster").set(monster)
    assert attacks(books, monster, True) == attacks(books, monster, False) == before


def test_everything_goes_back(books, session):
    """Two scripts can end up with each other's steps. With this seed they do."""
    rng = random.Random(22)
    session.set_expanded(True)
    places = books.fights.places
    monsters = rng.sample([m for m in range(224) if places.lists(m) == {True}], 10)
    for monster in monsters:
        lines(books, monster, 0).add_step(Spot(0, STEP, 0))
    for monster in rng.sample(monsters, 5):
        books.restore(DataRef(MONSTER, monster))
    for monster in rng.sample(monsters, 5):
        other = rng.choice([m for m in monsters if m != monster])
        entry(books, DataRef(MONSTER, monster), "Does the same as").set(other)
    changed = [m for m in range(224) if books.is_changed(DataRef(MONSTER, m))]
    for monster in rng.sample(changed, len(changed)):
        books.restore(DataRef(MONSTER, monster))
    session.set_expanded(False)
    assert not session.changed_tables()
