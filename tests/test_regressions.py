"""Mistakes that the editor once made, and must not make again."""

import pytest
from test_data import entry

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    AUTO,
    BATTLE,
    ITEM,
    LIGHTS,
    MEMBER,
    MONSTER,
    WORLD_PICTURE,
    DataRef,
)  # fmt: skip
from ff4workshop.model.maps import Npc
from ff4workshop.model.scripts import HALF, Choice
from ff4workshop.model.texts import TextRef
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.monsters import COUNTERS, TURN
from ff4workshop.services.event_editing import EventEditor
from ff4workshop.services.event_uses import EventUses
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom, find_entry, fits
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.names import Names
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.sound.book import SoundBook
from ff4workshop.services.switch_list import EVENTS, SwitchList
from ff4workshop.services.test_rom import copy_of, replace_event
from ff4workshop.services.testing import Options, Testing
from ff4workshop.services.text_uses import TextUses
from ff4workshop.services.texts import Texts
from ff4workshop.services.world_tiles import WorldTileSet


@pytest.fixture
def events(session) -> Events:
    return Events(Maps(session))


@pytest.fixture
def books(events) -> DataBooks:
    return DataBooks(events)


@pytest.fixture
def editor(events) -> EventEditor:
    return EventEditor(events, ObjectEditor(events.maps, events, MapEditor(events.maps)))


# Texts


DESCRIPTION, LINE = TextRef("itemDescription", 3), TextRef("mapDialog", 0, 0)


@pytest.mark.parametrize("code", ["{x00}", "{x02}", "{x05}", "{x03}", "{x04}"])
@pytest.mark.parametrize("ref", [LINE, DESCRIPTION])
def test_a_byte_cannot_swallow_the_end_of_a_text(session, events, code, ref):
    texts, lines = Texts(events.maps), events.map_lines(0)
    wrong = code == "{x00}" or ref == LINE and code in ("{x02}", "{x05}")
    for text in (f"Nice{code}", f"Nice{code} thing"):
        try:
            texts.set(ref, text)
        except DataError as error:
            assert code in str(error)
        else:
            assert not wrong or not text.endswith(code)
        now = events.map_lines(0)
        assert len(now) == len(lines) and now[1:] == lines[1:]
        build_rom(session)


# Events


def test_a_new_event_without_steps_is_listed(session, editor):
    session.set_expanded(True)
    while (event := editor.new_event()) < HALF:
        pass
    assert event in editor.events.numbers
    assert event in editor.events.choices(0, lines=False)[1]
    assert event in [row.number for row in SwitchList(editor).rows(EVENTS)]
    assert event not in list(editor.uses.free_events())
    # Without a name it is still there, as long as something runs it.
    npc = next(o for o in editor.maps.get(0).objects if isinstance(o, Npc))
    editor.set_choices(0, npc, [Choice(event)])
    session.set_entry("eventNames", event, b"")
    assert event in [row.number for row in SwitchList(editor).rows(EVENTS)]


def test_own_line_of_a_script_without_a_last_choice(session, editor):
    """Character 315 has no choice without conditions."""
    npc = next(o for o in editor.maps.get(324).objects if isinstance(o, Npc) and o.number == 315)
    before = editor.choices(npc)
    assert before[-1].conditions
    editor.set_line(324, npc, 0, 1)
    now = editor.choices(npc)
    assert now[: len(before)] == before and now[-1].event == 0
    assert editor._data(npc)[1][0] == 1
    build_rom(session)


# Things


def test_two_pages_never_have_the_same_battle(books, session):
    first, second = DataRef(AUTO, 0), DataRef(AUTO, 1)
    battle = books.fights.encounters.special(first)
    entry(books, first, "Battle").set(4)
    entry(books, second, "Battle").set(battle)
    before = dict(session._current)
    with pytest.raises(DataError, match="already a page"):
        books.restore(first)
    assert session._current == before
    books.restore(second)
    books.restore(first)
    assert not session.changed_tables()


def test_a_character_gets_the_original_spells_back(books, session):
    rydia = DataRef(MEMBER, 2)
    lists = next(s.data for s in books.sections(rydia) if s.shape == "spells")
    known = [spell for _, spell in lists.rows()]
    lists.add(5, next(value for value, _ in lists.choices() if value not in known))
    kind = ("White magic", "Black magic", "Call magic")[lists.kind]
    entry(books, rydia, kind).set(7)
    books.restore(rydia)
    assert not books.is_changed(rydia) and not session.changed_tables()


# The two sizes


def test_a_project_that_fits_can_go_back_to_1_mb(session):
    """The room for new monsters in the 2 MB ROM does not count for the original size."""
    monsters = session.entries("monsterProperties")
    for index in range(100):
        session.set_entry("monsterProperties", index, monsters[index] + bytes(4))
    assert fits(session)
    build_rom(session)
    session.set_expanded(True)
    assert fits(session) and fits(session, expanded=False)


# Tests


def test_battles_of_chests_can_be_tested(session, events):
    testing = Testing(events.maps, events)
    options = Options(testing.story.points[0])
    for battle in range(448, 456):
        assert testing.battle_map(battle, None) >= HALF
        testing.battle(options, battle)


def test_a_test_battle_changes_nothing_else(session, events):
    replace_event(session, 16, b"\xff")
    testing = Testing(events.maps, events)
    built = testing.battle(Options(testing.story.points[0]), 5)
    copy = copy_of(session)
    replace_event(copy, 16, bytes(3))
    for event in (15, 17, 18, 255):
        at, data = find_entry(copy, built, "eventScript", event), session.entries("eventScript")
        assert built[at : at + len(data[event])] == data[event]
    at = find_entry(copy, built, "eventScript", 16)
    assert built[at : at + 3] == bytes((0xEC, 5, 0xFF))
    assert session.entries("eventScript")[16] == b"\xff"


# Names and places


def test_does_the_same_as_means_all_of_it(books):
    """Roc Baby has the turns of Eagle, but does something else when it is attacked."""
    monsters = books.fights.monsters
    for ref in (row.ref for row in books.rows((MONSTER,))):
        for item in (e for section in books.sections(ref) for e in section.entries):
            if item.name == "Does the same as" and item.get() >= 0:
                for what in (TURN, COUNTERS):
                    scripts = {monsters.script(one, what) for one in (ref.index, item.get())}
                    assert len(scripts) == 1


def test_things_of_battles_that_run_by_themselves(books, session):
    lit_bolt, step = DataRef(ITEM, 194), "Which one"
    assert [use.data.kind for uses in books.uses(lit_bolt).values() for use in uses] == [AUTO]
    # The list follows when the battle uses something else.
    ref = next(iter(books.uses(lit_bolt).values()))[0].data
    item = next(
        e for section in books.sections(ref) for e in section.entries
        if e.name == step and dict(e.choices)[e.get()] == books.catalog.item(194)
    )  # fmt: skip
    item.set(0xCE)
    assert not books.uses(lit_bolt)
    assert any(use.data == ref for uses in books.uses(DataRef(ITEM, 0xCE)).values() for use in uses)


def test_a_battle_without_its_second_monster(books):
    """Battle 191 has a number of 0 there. The field can show that."""
    counts = [
        e for section in books.sections(DataRef(BATTLE, 191)) for e in section.entries
        if e.name == "How many"
    ]  # fmt: skip
    assert [e.get() for e in counts] == [1, 0]
    assert all(e.least <= e.get() for e in counts)


def test_lists_of_uses_follow_new_names(session, events, books, editor):
    """Every list that names maps, events and characters gives the new names."""
    texts, switches = Texts(events.maps), EventUses(events)
    text_uses, sounds = TextUses(events), SoundBook(books)
    story = next(
        ref for i in range(256) for ref in [TextRef("eventDialog1", i)]
        if any(use.event == 75 and not use.place for use in text_uses.of(ref))
    )  # fmt: skip

    def look() -> str:
        places = books.fights.places
        return repr([
            books.uses(DataRef(MEMBER, 3)), books.uses(DataRef(ITEM, 0x20)),
            [places.of_battle(i) for i in range(512)],
            [text_uses.of(ref) for ref in (story, TextRef("mapTitle", 1), LINE)],
            [switches.of_event(i) for i in range(256)],
            [switches.of_character(i) for i in range(512)],
            [sounds.uses(row.ref) for row in sounds.rows()],
        ])  # fmt: skip

    look()
    title = events.maps.map_fields["title"].read(session.entries("mapProperties")[150])
    texts.set(TextRef("mapTitle", title), "Tentplace")
    assert "Tentplace (map 150)" in look()
    editor.name_character(158, "Aunt Mia")
    assert "Aunt Mia" in look()
    editor.set_name(75, "Lost cat")
    assert "Lost cat" in look()


def test_map_lines_follow_new_names(session, events):
    said = next(
        (number, at) for number in range(256)
        for at, line in enumerate(events.map_lines(number)) if line.startswith("Cecil!")
    )  # fmt: skip
    Texts(events.maps).set(TextRef("characterNames", 0), "Bob")
    assert events.map_lines(said[0])[said[1]].startswith("Bob!")


def test_pictures_follow_names_and_lava(session, events):
    book = PictureBook(events.maps, Catalog(session, events.maps.labels))
    before = book.pages[DataRef(ATTACK_PICTURE, 20)].name
    Names(session).set("attackNames", 131 - 72, "Birth")
    assert book.pages[DataRef(ATTACK_PICTURE, 20)].name != before
    lava, world = book.pages[DataRef(LIGHTS, 6)], book.pages[DataRef(WORLD_PICTURE, 1)]
    assert "Lava" in lava.name
    colours = book.pages[lava.ref].colours[0]
    book.set_colours(lava, colours, dict.fromkeys(range(8), 0x03E0))
    page = book.pages[world.ref].colours[0]
    assert book.colour_values(page)[18:26] == [0x03E0] * 8
    assert [to_rgb(0x03E0)] * 8 == [tuple(c) for c in WorldTileSet(session, 1).colours(0)[18:26]]


# Characters that are on a map several times


def test_twins_are_named(editor, events):
    """Seven chocobos on one map have the same number, so a change is for all of them."""
    number, twins = next(
        (number, same) for number in range(256) if events.maps.is_used(number)
        for people in [events.maps.characters(number)] for who in {npc.number for npc in people}
        if len(same := [npc for npc in people if npc.number == who]) == 7
    )  # fmt: skip
    others = editor.sharers(number, twins[2])
    places = {(number, npc.x, npc.y) for npc in twins if npc is not twins[2]}
    assert places <= {use.place for use in others}
    # Alone, one of them gets a number of its own.
    editor.set_choices(number, twins[2], [Choice(5)], alone=True)
    now = [events.script_of(npc) for npc in events.maps.characters(number)]
    assert sum(script.clauses[0].event == 5 for script in now if script.clauses) == 1
