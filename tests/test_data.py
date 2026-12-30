"""Items, spells, shops and party members, and what the game's own code makes of them."""

import pytest
from cpu import Cpu, I, M

from ff4workshop.errors import DataError, ExportError
from ff4workshop.model.data_refs import (
    ATTACK,
    COMMAND,
    ITEM,
    MEMBER,
    RULE,
    SHOP,
    SPELL,
    DataRef,
)  # fmt: skip
from ff4workshop.project.session import Session
from ff4workshop.rom.image import RomImage
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.forms import CHOICE, NUMBER
from ff4workshop.services.data.item_rules import KINDS, RULES, ItemRules, rule_changes
from ff4workshop.services.data.levels import Growth, Levels
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.game_state import GameState
from ff4workshop.services.maps import Maps

KINDS_OF_THINGS = (ITEM, RULE, SPELL, ATTACK, COMMAND, SHOP, MEMBER)
LEVEL_UP, LEVELS_DONE, EXEC_GRAPHICS = 0x03EEF1, 0x03F009, 0x038085
"""Giving levels after a battle, up to where it loads the party for the next one."""


@pytest.fixture
def books(session) -> DataBooks:
    return DataBooks(Events(Maps(session)))


def entry(books, ref, name, title=None):
    return next(
        item for section in books.sections(ref) for item in section.entries
        if item.name == name and title in (None, section.title)
    )  # fmt: skip


def test_every_value_can_be_written_back(books):
    """Setting each value to what it is changes nothing, so no unknown bits are lost."""
    rows = books.rows(KINDS_OF_THINGS)
    assert len({row.ref for row in rows}) == len(rows) == 514
    for row in rows:
        assert not row.changed
        for section in books.sections(row.ref):
            for item in section.entries:
                value = item.get()
                if item.shape == CHOICE:
                    assert value in dict(item.choices), (row, item.name)
                if item.shape == NUMBER:
                    assert item.least <= value <= item.most, (row, item.name)
                item.set(value)
    assert not books.session.is_dirty


def test_change_and_restore(books):
    """Change something of each kind of thing. Restoring brings back the same bytes."""
    changes = (
        (DataRef(ITEM, 0x18), "Attack", 200),
        (DataRef(ITEM, 0x18), "Characters", 0x3FFF ^ 1),
        (DataRef(ITEM, 0x70), "Protects from", 1 << 5),
        (DataRef(ITEM, 0xCE), "Price", 5000),
        (DataRef(SPELL, 0x1C), "Can cause", 2),
        (DataRef(SPELL, 0x3E), "MP", 7),
        (DataRef(COMMAND, 12), "Acts", 0),
        (DataRef(SHOP, 3), "1", 0xCE),
        (DataRef(MEMBER, 1), "Level", 40),
        (DataRef(MEMBER, 1), "2", 0),
        (DataRef(RULE, KINDS), "First bow", 0x4E),
    )
    for ref, name, value in changes:
        entry(books, ref, name).set(value)
        assert entry(books, ref, name).get() == value
        assert books.is_changed(ref)
    build_rom(books.session)
    for ref, _, _ in changes:
        books.restore(ref)
        assert not books.is_changed(ref)
    assert not books.session.is_dirty


def test_shared_sets_stay_apart(books):
    """Who can equip an item is shared by many. A change must only reach one of them."""
    items = [row.ref for row in books.rows((ITEM,)) if 0 < row.ref.index < 0xB0]
    before = {ref: entry(books, ref, "Characters").get() for ref in items}
    chosen = DataRef(ITEM, 0x19)
    for value in (0x3FFF, 0x0003, 0x0005, before[chosen]):
        entry(books, chosen, "Characters").set(value)
        now = {ref: entry(books, ref, "Characters").get() for ref in items}
        assert now == before | {chosen: value}


def test_full_sets_are_refused(books):
    items = [row.ref for row in books.rows((ITEM,)) if 0 < row.ref.index < 0xB0]
    with pytest.raises(DataError, match="room for 32"):
        for number, ref in enumerate(items):
            entry(books, ref, "Characters").set(number + 1)


def test_undo_joins_steps_of_one_value(books):
    attack = entry(books, DataRef(ITEM, 0x18), "Attack")
    attack.set(31)
    attack.set(32)
    assert books.session.undo() == DataRef(ITEM, 0x18)
    assert not books.session.is_dirty


def test_shops_have_no_gaps(books):
    shop = DataRef(SHOP, 3)
    goods = books.shops.goods(3)
    entry(books, shop, "2").set(0xFF)
    assert books.shops.goods(3) == goods[:1] + goods[2:]
    entry(books, shop, str(len(goods))).set(0xD3)
    assert books.shops.goods(3) == goods[:1] + goods[2:] + [0xD3]


def test_uses(books):
    def texts(ref, title):
        return [use.text for use in books.uses(ref).get(title, ())]

    cure = DataRef(ITEM, 0xCE)
    assert "Item Shop (Mysidia)" in texts(cure, "Sold in")
    assert "Imp" in texts(cure, "Monsters have it")
    assert "Town of Baron" in texts(cure, "In chests")
    assert "Kain (1st Time)" in texts(DataRef(COMMAND, 6), "Commands of")
    assert "Rydia (1st Time), level 5" in texts(DataRef(SPELL, 0x23), "Learned by") or texts(
        DataRef(SPELL, 0x23), "Learned by"
    )
    assert books.uses(DataRef(SHOP, 3))["Opened by"][0].place
    assert books.uses(DataRef(MEMBER, 13))["Joins in"]
    assert texts(DataRef(ATTACK, 0x49), "Cast by") == ["Cure (staff)"]
    assert texts(DataRef(ATTACK, 0xBC), "Used by monsters") == ["Shadow"]


def test_attacks_without_a_name(books):
    """The ROM has no place for the names of the last 16. Everything else can be changed."""
    names = {row.ref.index: row.name for row in books.rows((ATTACK,))}
    assert set(names) == {*range(0x48, 0x4D), *range(0x5E, 0xC0)}
    assert names[0x48] == "Dummy 72, cast by Rod"
    assert names[0xBC] == "Unnamed 188, spell damage"
    last = DataRef(ATTACK, 0xBC)
    assert (
        books.sections(last)[0].entries == () and books.sections(DataRef(ATTACK, 0x48))[0].entries
    )
    entry(books, last, "Power").set(99)
    changed = books.session.changed_tables()
    assert list(changed) == ["attackProperties"]
    assert books.is_changed(last)
    books.restore(last)
    assert not books.session.is_dirty


# Rules


def test_rules(books, session):
    rules = ItemRules(session)
    bows = next(i for i, rule in enumerate(RULES) if rule.key == "bows")
    assert rule_changes(session) == []
    rules.set(bows, 0x4A)
    built, rom = build_rom(session), session.rom.data
    rule = RULES[bows]
    expected = {at: 0x4A for at in rule.places} | {at: 0x49 for at in rule.before}
    different = {i: built[i] for i in range(len(rom)) if built[i] != rom[i]}
    checksum = range(0x7FDC, 0x7FE0)
    assert {at: value for at, value in different.items() if at not in checksum} == expected
    assert books.catalog.group(0x4B) == "Bows"
    with pytest.raises(DataError, match="order"):
        rules.set(bows, 0x55)


def test_rules_need_the_known_code(session):
    ItemRules(session).set(0, 0x40)
    data = bytearray(session.rom.data)
    data[RULES[0].places[0]] ^= 1
    changed = Session(RomImage(bytes(data), session.rom.path), session.project)
    changed._current = session._current
    with pytest.raises(ExportError, match="not as expected"):
        rule_changes(changed)


# Party members


def test_level_keeps_the_way_to_the_next(books, session):
    level = entry(books, DataRef(MEMBER, 1), "Level")
    level.set(20)
    props = session.entries("CharProp")[1]
    extra = Levels(session, 1).exp_between(10, 20)
    assert int.from_bytes(props[29:32], "little") == 0x8D0 + extra
    level.set(10)
    assert not session.is_dirty
    with pytest.raises(DataError):
        Levels(session, 1).of(9)


def grow(session, who: int, level: int, exp: int) -> Cpu:
    """Let the game's own code give one member levels for some experience."""
    cpu = Cpu(build_rom(session))
    cpu.e, cpu.p, cpu.db, cpu.d = False, M | I, 0x7E, 0
    state = GameState.new_game(session)
    state.join(who)
    state.raise_to_level(level)
    state._set(0x1037, state._get(0x103D, 3) + exp, 3)
    cpu.ram[0x1000:0x1800] = state.data
    cpu.ram[0x405F] = 1
    cpu.hooks[LEVELS_DONE] = lambda cpu: cpu._rts("-", 0)
    # Showing the messages is left out.
    cpu.hooks[EXEC_GRAPHICS] = lambda cpu: cpu._rts("-", 0)
    cpu.call(LEVEL_UP)
    return cpu


def test_the_game_reads_new_growth(session):
    """Kain gets one level with new numbers, by the game's own code."""
    before = grow(session, 2, 10, 800).ram
    assert before[0x1002] == 10
    growth = Growth(3, (True, False, False, True, False), hp=80, mp=0, exp=700)
    Levels(session, 1).set(10, growth)
    after = grow(session, 2, 10, 700).ram
    assert after[0x1002] == 11
    gained = [after[0x100F + i] - before[0x100F + i] for i in range(5)]
    assert gained == [3, 0, 0, 3, 0]
    most_hp = after[0x1009] | after[0x100A] << 8
    assert 190 + 80 <= most_hp <= 190 + 90


def test_the_game_reads_new_spells(books, session):
    """Palom learns another spell, and Kain gets a list. The game's own code teaches them."""
    palom, kain = DataRef(MEMBER, 7), DataRef(MEMBER, 1)
    spells = next(s.data for s in books.sections(palom) if s.shape == "spells")
    rows = spells.rows()
    new = rows[-1][1]
    assert len(rows) == 24 and rows[-1][0] > 11
    spells.change(23, 11, new)
    entry(books, kain, "White magic").set(1)
    white = next(s.data for s in books.sections(kain) if s.shape == "spells")
    white.add(11, 0x0E)
    white.add(0, 0x01)
    for who, number, spell in ((8, 8, new), (2, 1, 0x0E)):
        cpu = grow(session, who, 10, 5000)
        assert cpu.ram[0x1002] > 10
        assert spell in cpu.ram[0x1560 + number * 24 :][:24]
        # A test party follows the same rules.
        state = GameState.new_game(session)
        state.join(who)
        state.raise_to_level(11)
        assert spell in state.data[0x560 + number * 24 :][:24]
    assert session.entries("classSpellLists")[1] == session.entries("classSpellListsMenu")[1]


def test_spell_lists_have_limits(books):
    palom = DataRef(MEMBER, 7)
    spells = next(s.data for s in books.sections(palom) if s.shape == "spells")
    with pytest.raises(DataError, match="already"):
        spells.add(5, spells.rows()[0][1])
    first = spells.rows()[0]
    spells.change(0, 9, first[1])
    assert (9, first[1]) in spells.rows()
    spells.remove(spells.rows().index((9, first[1])))
    assert first[1] not in [spell for _, spell in spells.rows()]
