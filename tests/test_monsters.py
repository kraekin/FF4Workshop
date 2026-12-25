"""Monsters and their scripts, as the window for monsters shows and changes them."""

import random

import pytest
from test_data import entry

from ff4workshop.errors import DataError, WorkshopError
from ff4workshop.model.data_refs import ATTACK, ITEM, MONSTER, DataRef
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.script_cases import Case, Condition
from ff4workshop.services.data.script_lines import CASE, STEP, WHEN, Spot
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps

IMP, EAGLE, TRICKER = 0, 2, 32
TURN, COUNTERS = "turn", "counters"
IMP_REF = DataRef(MONSTER, IMP)


@pytest.fixture
def books(session) -> DataBooks:
    return DataBooks(Events(Maps(session)))


def lines(books, monster, what=0):
    found = [s for s in books.sections(DataRef(MONSTER, monster)) if s.shape == "behaviour"]
    return found[what].data


def entry_of(entries, name):
    return next(one for one in entries if one.name == name)


def behaviour(books, monster) -> tuple:
    b = books.fights.behaviours
    return tuple(
        tuple((case.conditions, case.steps) for case in b.cases(monster, what))
        for what in (TURN, COUNTERS)
    )


def test_change_and_restore(books, session):
    entry(books, IMP_REF, "HP").set(777)
    entry(books, IMP_REF, "Attack", "Attack").set(99)
    entry(books, IMP_REF, "Name").set("Goblin")
    assert books.fights.monsters.name(IMP) == "Goblin"
    assert books.is_changed(IMP_REF)
    others = [i for i in range(224) if i != IMP and books.is_changed(DataRef(MONSTER, i))]
    assert not others
    books.restore(IMP_REF)
    assert not books.is_changed(IMP_REF)
    assert build_rom(session) == bytes(session.rom.data)


def test_values_are_shared_only_with_equals(books):
    before = [books.fights.monsters.parts(i) for i in range(224)]
    entry(books, IMP_REF, "Often").set(27)
    entry(books, IMP_REF, "Defense", "Defense").set(50)
    entry(books, IMP_REF, "Most speed").set(40)
    after = [books.fights.monsters.parts(i) for i in range(224)]
    assert [i for i in range(224) if before[i] != after[i]] == [IMP]


def test_lists_of_attacks(books):
    """The moon's list is for monsters in the last caves. Another editor mixes them up."""
    lists = books.fights.places.lists
    assert lists(IMP) == {False} and lists(TRICKER) == {True}
    assert lists(200) == {True}  # Zeromus, whom only an event starts.
    turn = [line.text for _, parts in lines(books, TRICKER).lines() for line in parts]
    assert "Peep" in turn
    entry(books, DataRef(MONSTER, TRICKER), "List of attacks").set(1)
    assert lists(TRICKER) == {False}
    now = [line.text for _, parts in lines(books, TRICKER).lines() for line in parts]
    assert now == turn, "it does the same from the other list"


def test_edit_a_script_by_its_lines(books, session):
    imp = lines(books, IMP)
    count = len(imp.lines())
    spot = imp.add_case(None)
    imp = lines(books, IMP)
    assert len(imp.lines()) == count + 1
    step = imp.add_step(spot)
    kinds = entry_of(lines(books, IMP).entries(step), "Do")
    kinds.set(next(number for number, text in kinds.choices if text == "Say something"))
    imp = lines(books, IMP)
    assert any(line.text.startswith("Say") for _, parts in imp.lines() for line in parts)
    assert books.is_changed(IMP_REF)
    while session.is_dirty:
        session.undo()
    assert not books.is_changed(IMP_REF)


def test_moving_and_removing(books):
    imp = lines(books, IMP)
    cases = behaviour(books, IMP)[0]
    spot = imp.move(Spot(1, CASE, 0), "up")
    assert spot.case == 0
    assert behaviour(books, IMP)[0][0] == cases[1]
    lines(books, IMP).move(spot, "down")
    assert behaviour(books, IMP)[0] == cases
    lines(books, IMP).remove(Spot(0, CASE, 0))
    assert behaviour(books, IMP)[0] == cases[1:]


def test_buttons_say_why(books):
    imp = lines(books, IMP)
    last = Spot(len(imp.lines()) - 1, CASE, 0)
    assert imp.why_not("up", None) and imp.why_not("when", last)
    assert not imp.why_not("step", last)
    assert imp.why_not("up", Spot(0, WHEN, 0)) and imp.why_not("remove", Spot(0, WHEN, 0))


def test_refused_scripts(books, session):
    save = books.fights.behaviours.save
    usual = Case((), b"\xc0")
    hurt = Condition(bytes.fromhex("0a000000"))
    for cases in (
        [],
        [Case((hurt,), b"\xc0")] * 9 + [usual],
        [Case((hurt,) * 5, b"\xc0"), usual],
        [Case((), b"\xc0" * 61)],
        [Case((hurt,), b"\xc0")],
    ):
        with pytest.raises(DataError):
            save(IMP, TURN, cases)
    with pytest.raises(DataError):
        save(IMP, COUNTERS, [usual])
    assert not session.is_dirty


def test_every_script_can_be_saved_again(books, session):
    b = books.fights.behaviours
    for monster in range(224):
        for what in (TURN, COUNTERS):
            b.save(monster, what, b.cases(monster, what))
    assert not session.changed_tables()


@pytest.mark.parametrize("seed", range(3))
def test_random_edits_stay_with_their_monster(books, session, seed):
    dice = random.Random(seed)
    expected = {i: behaviour(books, i) for i in range(224)}
    for _ in range(40):
        monster = dice.randrange(224)
        try:
            script = lines(books, monster, dice.choice((0, 0, -1)))
            shown = [line.spot for case, parts in script.lines() for line in (case, *parts)]
            action = dice.choice(("case", "when", "step", "remove", "up", "down"))
            spot = dice.choice(shown) if shown else None
            if script.why_not(action, spot):
                continue
            work = {"case": script.add_case, "when": script.add_condition,
                    "step": script.add_step, "remove": script.remove}  # fmt: skip
            work[action](spot) if action in work else script.move(spot, action)
        except WorkshopError:
            pass
        expected[monster] = behaviour(books, monster)
    assert {i: behaviour(books, i) for i in range(224)} == expected
    build_rom(session)
    for monster in range(224):
        if books.is_changed(DataRef(MONSTER, monster)):
            books.restore(DataRef(MONSTER, monster))
    assert build_rom(session) == bytes(session.rom.data)


def test_does_the_same_as(books):
    entry(books, IMP_REF, "Does the same as").set(TRICKER)
    assert books.fights.monsters.script(IMP, TURN) == books.fights.monsters.script(TRICKER, TURN)
    entry(books, IMP_REF, "HP").set(5)
    books.restore(IMP_REF)
    assert not books.is_changed(IMP_REF) and not books.is_changed(DataRef(MONSTER, TRICKER))


def test_uses(books):
    used = books.uses(DataRef(ATTACK, 0x5E)) if books.has_uses(DataRef(ATTACK, 0x5E)) else {}
    assert used is not None
    carriers = [use for uses in books.uses(DataRef(ITEM, 206)).values() for use in uses]
    assert any(use.data == IMP_REF for use in carriers)
    battles = [use.data.index for uses in books.uses(IMP_REF).values() for use in uses]
    assert battles[:3] == [0, 4, 5]


def test_text_steps_have_names(books):
    says = [
        line.text
        for monster in range(224)
        for what in (0, -1)
        for _, parts in lines(books, monster, what).lines()
        for line in parts
        if line.spot.part == STEP
    ]
    assert not [text for text in says if "{" in text]


def test_leaving_is_not_the_unused_command(books):
    acts = books.fights.behaviours.acts
    assert acts.new("leave") == b"\x92"
    assert (acts.kind(b"\x92"), acts.describe(b"\x92")) == ("leave", "Leave the battle")
    assert acts.entries(b"\x92", lambda step: None) == []
    assert acts.describe(b"\xe4").startswith("Do nothing")
    offered = dict(acts.entries(b"\xc0", lambda step: None)[0].choices)
    assert 0xE4 not in offered
    assert "only one attack" in acts.note([b"\x1d", b"\x92"])
