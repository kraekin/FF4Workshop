"""An "if" in an event: what belongs to it, and how it is edited, checked and followed."""

import pytest

from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.branches import (
    Branch,
    branches,
    is_balanced,
    skipped,
    taken,
    whole,
    with_lengths,
)
from ff4workshop.model.scripts import EventScript
from ff4workshop.project.session import Session
from ff4workshop.schema.tables import load_schema
from ff4workshop.services import step_editing as steps
from ff4workshop.services.event_editing import EventEditor
from ff4workshop.services.events import Events
from ff4workshop.services.extra_fields import running
from ff4workshop.services.game_state import GameState
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.step_checks import problems
from ff4workshop.services.step_editing import copied
from ff4workshop.services.story import Story
from ff4workshop.services.switch_list import COUNTERS, EVENTS, SWITCHES, SwitchList

BOTH = "F2 01 FC 01 00 05 00 00 00 F2 02 F2 03 FC 02 00 00 F2 04 FC 03 F2 06 FF"
"""One step, an "if" with two steps, "otherwise" with one, and a step after the end."""
NESTED = "FC 01 00 05 00 00 00 FC 01 00 06 00 00 00 F2 01 FC 03 FC 02 00 00 F2 02 FC 03 FF"
BARON, MISTY_CAVE = 0, 108


@pytest.fixture(scope="module")
def codec() -> ScriptCodec:
    return ScriptCodec(load_schema(), "event")


def script(codec, text: str) -> EventScript:
    return EventScript.parse(codec, bytes.fromhex(text))


@pytest.fixture
def editor(rom) -> EventEditor:
    session = Session.new(rom, "Test")
    session.set_expanded(True)
    maps = Maps(session)
    events = Events(maps)
    return EventEditor(events, ObjectEditor(maps, events, MapEditor(maps)))


def write(editor, event: int, text: str) -> None:
    codec = ScriptCodec(load_schema(), "event")
    editor.store(event, EventScript.parse(codec, bytes.fromhex(text)), "Test")


def names(part) -> list[str]:
    return [block.data.hex(" ").upper() for block in part]


# The model


def test_what_belongs_together(codec):
    part = script(codec, BOTH).parts[0]
    assert branches(part) == [Branch(1, 4, 6)]
    assert branches(script(codec, NESTED).parts[0]) == [Branch(1, None, 3), Branch(0, 4, 6)]
    assert whole(part, [1]) == {1, 2, 3, 4, 5, 6}
    assert whole(part, [4]) == {4, 5}
    assert whole(part, [6]) == set()
    assert skipped(part, 5) == {2, 3} and skipped(part, 7) == {5} and not skipped(part, 2)


def test_an_if_without_an_end_is_refused(codec):
    for text in ("FC 01 00 05 00 00 00 F2 01 FF", "FC 03 FF", "FC 02 00 00 FC 03 FF"):
        broken = script(codec, text)
        assert not is_balanced(broken.parts[0])
        with pytest.raises(DataError):
            steps.check(broken)


def test_lengths_are_worked_out(codec):
    data = with_lengths(script(codec, BOTH)).data
    # To behind "otherwise", and from there to behind the end.
    assert data[7:9] == bytes((8, 0)) and data[15:17] == bytes((4, 0))
    long = script(codec, "FC 01 00 05 00 00 00 " + "F2 01 " * 100 + "FC 03 FF")
    assert with_lengths(long).data[5:7] == bytes((202 & 0x7F, 202 >> 7))


def test_the_side_that_runs(codec):
    part = script(codec, BOTH).parts[0]
    for yes, wanted in ((True, [1, 2, 3, 6]), (False, [1, 4, 6])):
        assert [command.data[1] for command in taken(part, lambda _, yes=yes: yes)] == wanted
    ends = script(codec, "FC 01 00 05 00 00 00 FC 04 FC 03 F2 01 FF").parts[0]
    assert not list(taken(ends, lambda _: True)) and len(list(taken(ends, lambda _: False))) == 1


# Editing


def test_deleting(codec):
    event = script(codec, BOTH)
    assert names(steps.delete(event, [(0, 1)]).parts[0]) == ["F2 01", "F2 06"]
    assert is_balanced(steps.delete(event, [(0, 4)]).parts[0])
    assert steps.delete(event, [(0, 6)]) == event
    assert steps.delete(event, [(0, i) for i in range(8)]).parts[0] == ()


def test_copying(codec):
    event = script(codec, BOTH)
    assert len(steps.copied(event, [(0, 1)])) == 6
    assert names(steps.copied(event, [(0, 4), (0, 7)])) == ["F2 04", "F2 06"]


def test_moving(codec):
    event = script(codec, BOTH)
    moved, _ = steps.move(event, [(0, 0)], 1)
    assert branches(moved.parts[0]) == [Branch(0, 4, 6)] and names(moved.parts[0])[1] == "F2 01"
    moved, spots = steps.move(event, [(0, 1)], 1)
    assert names(moved.parts[0])[:2] == ["F2 01", "F2 06"] and spots == ((0, 2),)
    assert not steps.may_move(event, [(0, 6)], -2)
    twice = script(codec, NESTED)
    for place in range(7):
        for by in (-1, 1):
            if steps.may_move(twice, [(0, place)], by):
                assert is_balanced(steps.move(twice, [(0, place)], by)[0].parts[0])


def test_otherwise_comes_and_goes(codec):
    event = script(codec, "FC 01 00 05 00 00 00 F2 01 FC 03 FF")
    mark = codec.decode(bytes.fromhex("FC 02 00 00 FF"))[0]
    more = steps.set_otherwise(event, (0, 0), mark)
    assert steps.has_otherwise(more, (0, 0)) and not steps.has_otherwise(event, (0, 0))
    assert steps.set_otherwise(more, (0, 0), None) == event


# In the game's data


def test_following_an_event(editor):
    """The switches, counters and other events that a story point goes through."""
    other = editor.new_event()
    write(editor, other, "FC 06 01 03 02 FC 01 05 03 03 00 00 F2 C9 FC 03 FF")
    first = editor.new_event()
    run = running(other).hex(" ")
    write(
        editor,
        first,
        f"{run} {run} FC 01 00 C8 00 00 00 F2 CA FC 02 00 00 F2 CB FC 03 "
        "FC 06 02 03 F0 FC 01 86 03 00 00 00 F2 CC FC 03 FF",
    )
    state = GameState.new_game(editor.session)
    Story(editor.maps, editor.events).run(state, first, editor.maps.get(BARON))
    assert [n for n in range(200, 206) if state.switch(n)] == [201, 203]
    assert state.counter(3) == 0
    write(editor, first, f"{running(first).hex(' ')} F2 CD FF")
    Story(editor.maps, editor.events).run(state, first, None)
    assert state.switch(205)


def test_uses_and_the_browser(editor):
    other, first = editor.new_event(), 1
    write(editor, other, "F2 C8 FC 06 01 03 02 FC 0D 04 FF")
    write(editor, first, f"FC 01 00 C9 00 00 00 {running(other).hex(' ')} FC 03 FF")
    uses, rows = editor.uses, SwitchList(editor)
    outside = uses.of_event(first)
    assert outside and len(uses.of_event(other)) == len(outside)
    for use in uses.of_switch(200).on:
        # Whoever goes there has to find the event that is really there.
        assert use.place is None or use.event == first
    assert uses.of_switch(200).any and uses.of_switch(201).tests
    assert uses.of_counter(3).on and uses.of_counter(4).tests and not uses.of_counter(5).any
    assert [row.number for row in rows.rows(COUNTERS) if row.used] == [3, 4]
    assert any(group.uses for group in rows.groups(EVENTS, other))
    assert any(group.uses for group in rows.groups(SWITCHES, 201))
    rows.rename(COUNTERS, 3, "Frogs found")
    assert rows.rows(COUNTERS)[3].name == "Frogs found" == rows.own_name(COUNTERS, 3)
    assert other not in list(uses.free_events())
    write(editor, other, f"{running(first).hex(' ')} FF")
    assert editor.uses.of_event(first)


@pytest.mark.parametrize(
    ("number", "text", "word"),
    [
        (BARON, "FC 05 00 00 FF", "Choose the event"),
        (BARON, "FC 0A 63 00 08 FF", "no character"),
        (BARON, "FC 0A 0C 00 08 FF", None),
        (BARON, "FC 09 63 20 04 FF", "no character"),
        (BARON, "FC 0B 03 FF", None),
        (MISTY_CAVE, "FC 0B 03 FF", "mist of its own"),
        (512, "FC 07 10 10 01 FF", "inside a room"),
        (512, "FC 0B 01 FF", "inside a room"),
    ],
)
def test_warnings(editor, codec, number, text, word):
    found = problems(editor.events, script(codec, text), number)
    assert (word in found[0, 0]) if word else not found


def test_events_that_run_each_other_get_a_warning(editor, codec):
    first, second = editor.new_event(), editor.new_event()
    write(editor, first, f"{running(second).hex(' ')} FF")
    event = script(codec, f"{running(first).hex(' ')} FF")
    assert not problems(editor.events, event, BARON)
    write(editor, second, f"{running(first).hex(' ')} FF")
    assert "circle" in problems(editor.events, event, BARON)[0, 0]


DARK, FADE = "FD 01", "DA"
IF_88, IF_89 = "FC 01 00 58 00 00 00", "FC 01 00 59 00 00 00"
OTHER, END, LEAVE = "FC 02 00 00", "FC 03", "FC 04"
SOUND, QUIET = "FB 2F", "FB 00"


@pytest.mark.parametrize(
    ("text", "wrong"),
    [
        (f"{IF_88} {DARK} {OTHER} {FADE} {END} FF", {(0, 1)}),
        (f"{IF_88} {DARK} {LEAVE} {END} {FADE} FF", {(0, 1)}),
        (f"{IF_88} {DARK} {END} {FADE} FF", set()),
        (f"{DARK} {IF_88} {FADE} {OTHER} {FADE} {END} FF", set()),
        (f"{DARK} {IF_88} {FADE} {END} FF", {(0, 0)}),
        (f"{IF_88} {DARK} {END} {IF_88} {FADE} {END} FF", set()),
        (f"{IF_88} {DARK} {END} {IF_89} {FADE} {END} FF", {(0, 1)}),
        (f"{IF_88} {DARK} {END} F2 58 {IF_88} {FADE} {END} FF", set()),
        (f"{IF_88} {DARK} {END} F3 58 {IF_88} {FADE} {END} FF", {(0, 1)}),
        (f"{IF_88} {SOUND} {OTHER} {QUIET} {END} FF", {(0, 1)}),
        (f"{SOUND} {IF_88} {QUIET} {OTHER} {QUIET} {END} FF", set()),
        (f"{DARK} FC 05 2C 01 FF", set()),
        (f"{SOUND} FC 05 2C 01 FF", set()),
        (f"{DARK} FC 05 2D 01 FF", {(0, 0)}),
    ],
)
def test_warnings_follow_every_way(editor, codec, text, wrong):
    """Event 300 brings back the picture and the quiet, and 301 only does so on one side."""
    editor.session.set_expanded(True)
    editor.store(300, script(codec, f"{FADE} {QUIET} FF"), "Test")
    editor.store(301, script(codec, f"{IF_89} FC 05 2C 01 {END} FF"), "Test")
    assert set(problems(editor.events, script(codec, text), BARON)) == wrong


def test_the_end_of_an_if_is_not_copied_alone(codec):
    event = script(codec, f"E9 01 {IF_88} E9 02 {OTHER} E9 03 {END} E9 04 FF")
    keys = lambda *places: [b.key for b in copied(event, [(0, i) for i in places])]  # noqa: E731
    assert keys(5) == []
    assert keys(2, 5, 6) == keys(2, 6) == ["wait", "wait"]
    assert keys(3, 5) == ["wait"]
    assert keys(1, 5) == ["if", "wait", "otherwise", "wait", "endIf"]
