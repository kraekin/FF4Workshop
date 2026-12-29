"""Events and conditions in the form that can be edited."""

import pytest

from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.maps import EventTrigger, Npc
from ff4workshop.model.scripts import (
    SONGS,
    Block,
    Choice,
    EventScript,
    read_choices,
    split_lines,
    write_choices,
)
from ff4workshop.project.document import Project
from ff4workshop.project.session import Session
from ff4workshop.schema.tables import load_schema
from ff4workshop.services import step_editing as steps
from ff4workshop.services.cutscenes.names import CUTSCENES
from ff4workshop.services.event_editing import EventEditor, NoFreeEvent
from ff4workshop.services.events import Events
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.paths import walks
from ff4workshop.services.step_checks import StepChecks, problems
from ff4workshop.services.step_fields import Amount, Context, Pick, place_of, with_place
from ff4workshop.services.step_kinds import KINDS, kind_of
from ff4workshop.services.step_text import PARTY

NO_LAST_CLAUSE = {220, 224, 315, 355}
"""Character scripts of the original whose last event has conditions."""
BARON, KAIPO_INN = 0, 14


@pytest.fixture(scope="module")
def codec() -> ScriptCodec:
    return ScriptCodec(load_schema(), "event")


def script(codec, text: str) -> EventScript:
    return EventScript.parse(codec, bytes.fromhex(text))


def block(codec, text: str) -> Block:
    return Block(tuple(codec.decode(bytes.fromhex(text))))


@pytest.fixture
def editor(session) -> EventEditor:
    maps = Maps(session)
    events = Events(maps)
    return EventEditor(events, ObjectEditor(maps, events, MapEditor(maps)))


def things(editor, number, kind):
    return [item for item in editor.maps.get(number).objects if isinstance(item, kind)]


# Parts and steps. These need no ROM.


def test_the_answer_no_is_a_part_of_its_own(codec):
    asks = script(codec, "F8 01 C0 FF C1 FF 12")
    assert [len(part) for part in asks.parts] == [2, 1] and asks.rest == b"\x12"
    assert asks.data == bytes.fromhex("F8 01 C0 FF C1 FF 12")
    # Without the question, its answer goes away. With a new one, there is an empty answer.
    plain = steps.delete(asks, [(0, 0)])
    assert plain.data == bytes.fromhex("C0 FF")
    again, spots = steps.insert(plain, None, [block(codec, "F8 02")])
    assert again.data == bytes.fromhex("C0 F8 02 FF FF") and spots == ((0, 1),)


def test_steps_go_after_the_chosen_one(codec):
    event = script(codec, "C0 EB 02 02 01 12 C2 FF")
    new = [block(codec, "C3")]
    assert steps.insert(event, (0, 0), new)[0].data.hex() == "c0c3eb02020112c2ff"
    assert steps.insert(event, (0, 1), new)[0].data.hex() == "c0eb02020112c3c2ff"
    grown, spots = steps.insert(event, (0, 1, 0), new)
    assert grown.data.hex() == "c0eb020301c312c2ff" and spots == ((0, 1, 1),)
    # Something else than a movement cannot join the group.
    assert steps.insert(event, (0, 1, 0), [block(codec, "DA")])[0].data.hex() == (
        "c0eb02020112dac2ff"
    )


def test_moving_joining_and_splitting(codec):
    event = script(codec, "00 11 22 DA FF")
    moved, spots = steps.move(event, [(0, 0), (0, 1)], 1)
    assert moved.data.hex() == "220011daff" and spots == ((0, 1), (0, 2))
    assert not steps.may_move(event, [(0, 0), (0, 2)], 1)
    assert not steps.may_move(event, [(0, 3)], 1)
    joined, spots = steps.join(event, [(0, 0), (0, 1), (0, 2)])
    assert joined.data.hex() == "eb0103001122daff" and spots == ((0, 0),)
    inside, spots = steps.move(joined, [(0, 0, 2)], -1)
    assert inside.data.hex() == "eb0103002211daff" and spots == ((0, 0, 1),)
    assert steps.split(joined, (0, 0))[0].data == event.data
    assert not steps.may_join(event, [(0, 2), (0, 3)])


def test_repeating_one_step(codec):
    event = script(codec, "C1 FF")
    three = steps.set_times(event, (0, 0), 3)
    assert three.data.hex() == "eb0301c1ff" and steps.times_of(three, (0, 0)) == 3
    assert steps.set_times(three, (0, 0), 1).data == event.data


def test_copying_and_deleting_several(codec):
    event = script(codec, "EB 02 02 01 12 DA C2 FF")
    assert [b.data.hex() for b in steps.copied(event, [(0, 0, 1), (0, 1)])] == ["eb020112", "da"]
    assert steps.delete(event, [(0, 0, 0), (0, 2)]).data.hex() == "eb020112daff"
    assert steps.delete(event, [(0, 0, 0), (0, 0, 1)]).data.hex() == "dac2ff"


def test_what_the_game_would_misread_is_refused(codec):
    steps.check(script(codec, "F4 FF F8 01 FF FF"))
    with pytest.raises(DataError, match="after a question"):
        steps.check(EventScript(((block(codec, "F7 D5"), block(codec, "F4 FF")),)))
    with pytest.raises(DataError, match="same time"):
        steps.check(EventScript(((Block(block(codec, "C0").commands * 64, 1),),)))
    with pytest.raises(DataError, match="times"):
        steps.check(EventScript(((Block(block(codec, "C0").commands, 0),),)))


def test_music_that_does_not_exist_is_refused(codec, session):
    """The game reads past its list of songs, and freezes."""
    assert len(session.entries("songScripts")) == SONGS
    steps.check(script(codec, "FA 45 EA 45 FF"))
    for song in ("FA 46", "EA 47", "F8 01 FF FA 47"):
        with pytest.raises(DataError, match="no music"):
            steps.check(script(codec, f"{song} FF"))


def test_choices():
    choices = (Choice(300, ((5, True), (6, False))), Choice(12, ((7, False),)), Choice(0))
    data = write_choices(choices, (3, 4))
    assert data.hex() == "fe0506fdfdff2c07ff0cff000304"
    front, lines = split_lines(data)
    assert read_choices(front) == choices and lines == (3, 4)
    for wrong in ((), (Choice(1, ((2, True),)),), (Choice(255),), (Choice(511),),
                  (Choice(1, ((253, True),)), Choice(0))):  # fmt: skip
        with pytest.raises(DataError):
            write_choices(wrong)
    with pytest.raises(DataError):
        write_choices((Choice(1),), (253,))


# The original game


def test_every_event_stays_the_same(session, codec):
    entries = session.entries("eventScript")
    asks = [i for i in range(256) if len(EventScript.parse(codec, entries[i]).parts) > 1]
    assert asks == [10, 13, 47, 72, 159, 201, 202, 211]
    for index in range(256):
        assert EventScript.parse(codec, entries[index]).data == entries[index], index


def test_every_choice_stays_the_same(session):
    for table in ("triggerScript", "npcScript"):
        entries = session.entries(table)
        for index in range(len(entries) - 1):
            data = entries[index]
            if len(data) < 2 or (table == "npcScript" and index in NO_LAST_CLAUSE):
                continue
            front, lines = split_lines(data)
            assert write_choices(read_choices(front), lines) == data, (table, index)


def test_every_step_can_be_edited(editor):
    """Each field gives back what it read, so opening a step never changes it."""
    events, unknown = editor.events, set()
    for event in range(1, 255):
        for _, command, here in events.flow(event, BARON):
            kind, context = kind_of(command), Context(events, here)
            assert kind.id != "unknown" or command.key == "unknownFC"
            for field in kind.fields_for(command.data):
                value = field.get(command.data)
                assert field.put(command.data, value) == command.data, (event, command)
                if isinstance(field, Amount) and value > field.most:
                    unknown.add((kind.id, value))
                if isinstance(field, Pick) and kind.id == "song":
                    assert value in field.names(context, command.data)[1]
    assert not unknown


def test_new_steps_are_what_they_say(editor):
    for number in (BARON, KAIPO_INN):
        context = Context(editor.events, number, (0,))
        for kind in KINDS:
            command = editor.command(kind.start(context))
            assert kind_of(command) is kind
            for field in kind.fields_for(command.data):
                if isinstance(field, Pick):
                    assert field.get(command.data) in field.names(context, command.data)[1]
    assert CUTSCENES == 0x41


def test_places_for_a_map_change():
    room = bytes.fromhex("FE 1B 45 06 20")
    assert place_of(room) == (27, 5, 6)
    high = with_place(room, 300, 7, 8, 3)
    assert high.hex() == "fe2cc708a0" and place_of(high) == (300, 7, 8)
    world = with_place(high, 513, 200, 100, 0)
    assert world.hex() == "fefcc86420" and place_of(world) == (513, 200, 100)


# Editing the project


def test_an_edited_event_can_be_undone(editor):
    session = editor.session
    before = session.entries("eventScript")[5]
    editor.add(5, None, [Block((editor.command(b"\xda"),))], BARON)
    assert session.entries("eventScript")[5] == before[:-1] + b"\xda\xff"
    assert session.undo_name == "Add step"
    assert session.undo() == BARON
    assert session.entries("eventScript")[5] == before


def test_new_events_use_up_the_leftovers_first(editor):
    session, made = editor.session, []
    trigger_script = 0

    def use(event):
        nonlocal trigger_script
        while session.entries("triggerScript")[trigger_script]:
            trigger_script += 1
        session.set_entry("triggerScript", trigger_script, write_choices((Choice(event),)))
        made.append(event)

    with pytest.raises(NoFreeEvent):
        for _ in range(20):
            use(editor.new_event())
    assert made == [64, 75, 76]
    session.set_expanded(True)
    use(editor.new_event(like=5))
    assert made[-1] == 256 and editor.events.data(256) == editor.events.data(5)
    assert editor.events.name(256) == f"{editor.events.name(5)} (copy)"
    assert editor.new_event() == 257
    names = {editor.events.name(event) for event in made}
    assert len(names) == len(made)


def test_a_tile_gets_a_script_of_its_own(editor):
    number, item, others = next(
        (number, item, others)
        for number in range(255)
        if editor.maps.is_used(number)
        for item in things(editor, number, EventTrigger)
        if (others := editor.sharers(number, item))
    )
    other = others[0].place
    old = editor.choices(item)
    editor.set_choices(number, item, [Choice(5, ((1, True),))], alone=True)
    item = things(editor, number, EventTrigger)[0]
    new = next(
        t
        for t in things(editor, number, EventTrigger)
        if editor.choices(t)[0] == Choice(5, ((1, True),))
    )
    # There is always a last choice without conditions.
    assert editor.choices(new)[-1] == Choice(0)
    left = next(t for t in things(editor, other[0], EventTrigger) if (t.x, t.y) == other[1:])
    assert editor.choices(left) == old
    assert item is not None


def test_a_character_gets_the_lines_an_event_needs(editor):
    npc = next(
        npc for npc in things(editor, BARON, Npc) if editor.session.entries("npcScript")[npc.number]
    )
    says = next(e for e in range(1, 255) if editor.events.commands(e)
                and editor.events.commands(e)[0].data == b"\xee\x00")  # fmt: skip
    editor.set_choices(BARON, npc, [Choice(says, ((3, True),)), Choice(0)])
    assert editor.events.line_numbers(npc.number) == (0,)
    editor.set_line(BARON, npc, 0, 4)
    assert editor.events.line_numbers(npc.number) == (4,)
    editor.set_choices(BARON, npc, [Choice(0)])
    assert editor.events.line_numbers(npc.number) == ()


def test_high_events_need_the_big_rom(editor):
    npc = things(editor, BARON, Npc)[0]
    with pytest.raises(DataError, match="2 MB"):
        editor.set_choices(BARON, npc, [Choice(300)])


def test_uses(editor):
    uses = editor.uses
    assert any("new game" in use.text for use in uses.of_event(16))
    assert any("Enterprise flies" in use.text for use in uses.of_event(102))
    assert any("Enterprise flies" in use.text for use in uses.of_switch(49).tests)
    magnetism = uses.of_switch(225)
    assert magnetism.off and any("Magnetism" in use.text for use in magnetism.tests)
    assert not uses.of_switch(editor.free_switch()).any
    editor.name_switch(200, "  Found   the cat ")
    assert editor.events.labels.switch(200) == "Found the cat"
    editor.name_switch(200, "")
    assert editor.events.labels.switch(200) == "Switch 200"


def test_names_are_saved_with_the_project(editor, tmp_path):
    editor.set_name(5, "Größe")
    path = tmp_path / "names.ff4proj"
    editor.session.save(path)
    again = Session(editor.session.rom, Project.load(path))
    assert Events(Maps(again)).name(5) == "Größe"


# Looking at events


def test_walks(editor, codec):
    trigger = next(iter(things(editor, 2, EventTrigger)), EventTrigger(0, 10, 10, 1, b""))
    npc = things(editor, 2, Npc)[0]
    event = script(codec, "C1 EB 02 02 C2 01 09 C5 FF")
    x, y = trigger.x, trigger.y
    party, walker = walks(editor.events, event, 2, trigger, (0, 1))
    assert party.who == PARTY and party.before == ((x, y), (x + 1, y))
    assert party.now == ((x + 1, y), (x + 1, y + 1), (x + 1, y + 2))
    assert walker.now == ((npc.x, npc.y), (npc.x + 1, npc.y), (npc.x + 2, npc.y))
    (jump,) = walks(editor.events, event, 2, trigger, (0, 2))
    assert jump.now == ((npc.x + 2, npc.y), (npc.x + 4, npc.y))
    (turn,) = walks(editor.events, event, 2, trigger, (0, 3))
    assert len(turn.now) == 1


def test_warnings_only_for_what_is_new(editor, codec, rom):
    events = editor.events
    checks = StepChecks(events, Events(Maps(Session.new(rom, "Original"))))
    for number in (BARON, 2, 3, 34):
        for found in events.on_map(editor.maps.get(number)):
            for clause in found.clauses:
                if clause.event:
                    assert not checks.of(clause.event, number, found.lines)
    wrong = problems(events, script(codec, "B0 EF 63 EE 02 EB 01 02 01 02 FF"), KAIPO_INN)
    assert [spot for spot in sorted(wrong)] == [(0, 0), (0, 1), (0, 2), (0, 3)]


def test_a_sound_that_never_ends_gets_a_warning(editor, codec):
    def warned(text: str) -> list:
        return sorted(problems(editor.events, script(codec, text), BARON))

    assert warned("FB 47 E9 04 FF") == [(0, 0)]
    assert warned("FB 37 FF") == warned("FB 47 E9 04 FB 00 FF") == warned("FB 47 FA 05 FF") == []
    assert warned("FB 47 F8 00 FB 00 FF FF") == [(0, 0)]
    assert warned("F8 00 FB 47 FF FB 00 FF") == [(0, 1)]


def test_a_map_that_would_stay_black_gets_a_warning(editor, codec):
    """After an original cutscene that ends in the dark."""

    def warned(text: str) -> list:
        return sorted(problems(editor.events, script(codec, text), BARON))

    assert warned("FD 00 FE 00 90 1B 00 FF") == [(0, 1)]
    assert warned("FD 00 FE 00 90 1B 20 FF") == warned("FD 00 FE 00 90 1B 00 C6 DA FF") == []
    assert warned("FD 00 FF") == [(0, 0)]
    # This one ends as bright as it began.
    assert warned("FD 12 FE 00 90 1B 00 FF") == []


def test_an_event_at_the_same_tile_of_another_map_counts(editor):
    """A shared event must never change without a question."""
    uses = editor.uses
    for event in range(1, 255):
        for use in uses.of_event(event):
            if use.place is None:
                continue
            number, x, y = use.place
            here = [o for o in editor.maps.get(number).objects
                    if isinstance(o, EventTrigger | Npc) and (o.x, o.y) == (x, y)]  # fmt: skip
            others = editor.others_that_run(event, number, here[0])
            assert len(others) == len(uses.of_event(event)) - 1
