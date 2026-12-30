"""Edited events, run with the game's own code."""

import random

import pytest
from cpu import Cpu
from test_expansion import note_events, ready
from test_testing import MAIN_LOOP, RUN_EVENT

from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.model.maps import FIRST_WORLD_MAP, EventTrigger, GameTrigger, Npc
from ff4workshop.model.scripts import Block, Choice, EventScript, read_choices, split_lines
from ff4workshop.project.session import Session
from ff4workshop.services import records
from ff4workshop.services.event_editing import EventEditor
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.paths import walks
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.step_text import PARTY
from ff4workshop.services.story import load_points
from ff4workshop.services.test_sheet import build, load_sheets
from ff4workshop.services.testing import Options, Testing

ROOM = 27
RUN_TRIGGER, NPC_TALK = 0x00EFA5, 0x00F03F
SWITCHES, MAP_HIGH = 0x1280, 0x1701
CHECK_IN_THE_AIR = 0x009B3D
VEHICLE, HEIGHT, WORLD = 0x1704, 0x06B7, 0x1700
NPC_PLACE, NPC_SIZE = 0x904, 15
NO = 0x6DB
"""Where the game keeps the answer to a question. ($00:EA8F on, EventCmd_f8)"""


@pytest.fixture(scope="module")
def answer(rom) -> int:
    """The address where the game looks at the answer to yes or no."""
    # lda $DB, beq +7, jsr FindEventTerminator, inx, stx $09D3
    at = rom.data.find(bytes.fromhex("A5DBF00720"))
    while rom.data[at + 7 : at + 11] != bytes.fromhex("E88ED309"):
        at = rom.data.find(bytes.fromhex("A5DBF00720"), at + 1)
    return 0x8000 + at


def make_editor(rom) -> EventEditor:
    maps = sample(Session.new(rom, "Test"), [["expand"], ["room", ROOM, 14]])
    events = Events(maps)
    editor = EventEditor(events, ObjectEditor(maps, events, MapEditor(maps)))
    editor._objects.add(ROOM, EventTrigger, 3, 4)
    for place in range(2):
        editor._objects.add(ROOM, Npc, 5 + 3 * place, 8)
    return editor


@pytest.fixture
def editor(rom) -> EventEditor:
    return make_editor(rom)


def the(editor, kind, place=0):
    found = [o for o in editor.maps.get(ROOM).objects if isinstance(o, kind)]
    return found[place]


def put(editor, item, data: str) -> int:
    """Let something run a new event."""
    event = editor.new_event()
    codec = ScriptCodec(editor.session.schema, "event")
    editor.store(event, EventScript.parse(codec, bytes.fromhex(data)), "Test")
    editor.set_choices(ROOM, item, [Choice(event)], alone=isinstance(item, EventTrigger))
    return event


def run_now(editor, hook=None) -> Cpu:
    """Start the test ROM with the tile's event, and let it run to its end."""
    testing = Testing(editor.maps, editor.events)
    script = editor.events.script_of(the(editor, EventTrigger))
    options = Options(load_points()[16])
    cpu = Cpu(testing.script(options, ROOM, script, script.clauses[0], run=True))
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    if hook:
        cpu.hooks[hook[0]] = hook[1]
    cpu.run(RUN_EVENT if script.clauses[0].event < 256 else RUN_EVENT + 7)
    cpu.tap_a = True
    cpu.run(MAIN_LOOP, limit=14_000_000)
    return cpu


def switch(cpu, number) -> int:
    return cpu.ram[SWITCHES + (number >> 3)] >> (number & 7) & 1


@pytest.mark.parametrize("seed", range(4))
def test_people_walk_where_the_map_shows_it(editor, seed):
    """Random movements, alone, repeated and at the same time."""
    chosen, blocks = random.Random(seed), []
    for _ in range(9):
        who = chosen.sample((0, 1, PARTY), chosen.randint(1, 3))
        what = [w << 4 | chosen.choice((0, 1, 2, 3, 5, 6, 7, 9 if w != PARTY else 4)) for w in who]
        commands = tuple(editor.command(bytes((each,))) for each in what)
        times = chosen.choice((1, 2))
        blocks.append(Block(commands, None if len(commands) == times == 1 else times))
    event = put(editor, the(editor, EventTrigger), "FF")
    editor.add(event, None, blocks)
    cpu, item, script = run_now(editor), the(editor, EventTrigger), editor.events.script(event)
    ends = {0: (5, 8), 1: (8, 8), PARTY: (3, 4)}
    for index in range(len(blocks)):
        for walk in walks(editor.events, script, ROOM, item, (0, index)):
            assert walk.now[0] == ends[walk.who]
            ends[walk.who] = walk.now[-1]
    at = [NPC_PLACE + NPC_SIZE * place for place in range(2)]
    assert [(cpu.ram[a], cpu.ram[a + 2]) for a in at] == [ends[0], ends[1]]
    assert (cpu.ram[0x1706], cpu.ram[0x1707]) == ends[PARTY]


@pytest.mark.parametrize("no", [False, True])
def test_the_answer_decides_the_part(editor, answer, no):
    put(editor, the(editor, EventTrigger), "F8 05 F2 C8 FF F2 C9 FF")

    def choose(cpu):
        cpu.ram[NO] = no

    cpu = run_now(editor, (answer, choose))
    assert (switch(cpu, 200), switch(cpu, 201)) == (not no, no)


def test_an_event_from_256_on_runs(editor):
    for event in list(editor.uses.free_events())[:3]:
        editor.set_name(event, f"Taken {event}")
    event = put(editor, the(editor, EventTrigger), "EB 03 01 C1 F2 C8 E0 CE FF")
    assert event == 256
    cpu = run_now(editor)
    assert switch(cpu, 200) and (cpu.ram[0x1706], cpu.ram[0x1707]) == (6, 4)


def test_the_game_picks_the_same_choice(editor):
    """Random conditions, more than the original ever has, and events from everywhere."""
    chosen, trigger, npc = random.Random(5), the(editor, EventTrigger), the(editor, Npc)
    events = [5, 254, 256, 383, 384, 510]
    choices = [
        Choice(event, tuple((s, chosen.random() < 0.5) for s in chosen.sample(range(253), 1 + i)))
        for i, event in enumerate(events)
    ]  # fmt: skip
    editor.set_choices(ROOM, trigger, choices, alone=True)
    editor.set_choices(ROOM, npc, choices)
    trigger = the(editor, EventTrigger)
    built, seen = build_rom(editor.session), set()
    for turn in range(60):
        data = bytearray(chosen.randbytes(31) + b"\0")
        # Make one of them fit, or random switches would never do that.
        for number, on in choices[turn % len(choices)].conditions:
            mask = 1 << (number & 7)
            data[number >> 3] = data[number >> 3] | mask if on else data[number >> 3] & ~mask
        wanted = next(
            (c.event for c in choices
             if all(data[n >> 3] >> (n & 7) & 1 == on for n, on in c.conditions)), 0,
        )  # fmt: skip
        for routine, number in ((RUN_TRIGGER, trigger.script), (NPC_TALK, npc.number)):
            cpu = ready(built)
            cpu.ram[SWITCHES : SWITCHES + 32] = data
            ran = note_events(cpu)
            cpu.a = number & 0xFF
            cpu.call(routine)
            assert ran == ([wanted] if wanted else []), (turn, hex(routine))
        seen.add(wanted)
    assert seen >= set(events)


def test_moved_trigger_scripts_pick_the_same(rom, editor):
    """Every trigger script of the original, in the original ROM and in the big one."""
    chosen, built = random.Random(2), build_rom(editor.session)
    scripts = Session.new(rom, "Test").entries("triggerScript")
    for index in range(255):
        if len(scripts[index]) < 2:
            continue
        switches, results = chosen.randbytes(32), []
        for data in (rom.data, built):
            cpu = ready(data)
            cpu.ram[SWITCHES : SWITCHES + 32] = switches
            results.append(note_events(cpu))
            cpu.a = index
            cpu.call(RUN_TRIGGER)
        assert results[0] == results[1], index


def test_own_lines_reach_the_game(editor):
    npc = the(editor, Npc)
    editor.set_choices(ROOM, npc, [Choice(256, ((9, True),)), Choice(1)], lines=(7,))
    front, lines = split_lines(editor.session.entries("npcScript")[npc.number])
    assert read_choices(front) == (Choice(256, ((9, True),)), Choice(1)) and lines == (7,)
    cpu = ready(build_rom(editor.session))
    ran = note_events(cpu)
    cpu.a = npc.number
    cpu.call(NPC_TALK)
    assert ran == [1] and cpu.ram[0xA49] == 7


# The ready-made scenes of the test sheet


def scene(rom, name: str, begin=None, answer=None) -> Cpu:
    """Make the test ROM of a check, run the scene or talk to the last character."""
    maps = Maps(Session.new(rom, "Test"))
    testing = Testing(maps, Events(maps))
    check = next(c for sheet in load_sheets(testing) for c in sheet.checks if c.id == name)
    cpu = Cpu(build(testing, check))
    for sound in (0x048000, 0x048004):
        cpu.hooks[sound] = lambda cpu: cpu._rtl("-", 0)
    if answer:
        cpu.hooks[answer[0]] = lambda cpu: cpu.ram.__setitem__(NO, answer[1])
    cpu.run(MAIN_LOOP if begin else RUN_EVENT + 7)
    cpu.tap_a = True
    if begin:
        begin(cpu, sample(maps.session, check.start["edit"]))
    else:
        cpu.run(MAIN_LOOP, limit=20_000_000)
    return cpu


def new_person(cpu) -> tuple[int, int]:
    at = NPC_PLACE + NPC_SIZE * 11
    return cpu.ram[at], cpu.ram[at + 2]


@pytest.mark.parametrize("yes", [True, False])
def test_the_quest(rom, answer, yes):
    """Talk, step on the tile, and talk again, with the switches the game sets itself."""
    npc, trigger, party = [], [], range(0x1440, 0x1440 + 96)

    def play(cpu, maps):
        things = maps.get(0).objects
        npc.append([o for o in things if isinstance(o, Npc)][-1].number)
        trigger.append([o for o in things if isinstance(o, EventTrigger)][-1].script)

        def talk(routine, number):
            cpu.a = number & 0xFF
            cpu.call(routine)
            return [switch(cpu, which) for which in (200, 201, 202)]

        before = [cpu.ram[at] for at in party]
        assert talk(RUN_TRIGGER, trigger[0]) == [0, 0, 0]
        assert talk(NPC_TALK, npc[0]) == [0, 0, yes]
        if not yes:
            return
        assert talk(NPC_TALK, npc[0]) == [0, 0, 1]
        assert talk(RUN_TRIGGER, trigger[0]) == [1, 0, 1]
        assert before == [cpu.ram[at] for at in party]
        assert talk(NPC_TALK, npc[0]) == [1, 1, 1]
        after = [cpu.ram[at] for at in party]
        assert 0xCE in after[::2] and after != before
        assert talk(NPC_TALK, npc[0]) == [1, 1, 1]
        assert after == [cpu.ram[at] for at in party]

    scene(rom, "m10/quest", play, (answer, not yes))


def test_scene_of_two_walks(rom):
    cpu = scene(rom, "m10/path")
    assert new_person(cpu) == (14, 26) and (cpu.ram[0x1706], cpu.ram[0x1707]) == (16, 26)


def test_scene_in_two_places(rom):
    cpu = scene(rom, "m10/travel")
    assert (cpu.ram[0x1702], cpu.ram[0x1706], cpu.ram[0x1707]) == (0, 16, 27)


@pytest.mark.parametrize("trigger, world", [(45, 0), (47, 1)])
def test_what_the_game_checks_while_flying(editor, trigger, world):
    """The world maps ask for the changed script by itself while the Enterprise is in the air."""
    source, number = GameTrigger(trigger), FIRST_WORLD_MAP + world
    choices = [Choice(5, ((9, True), (10, False))), Choice(6, ((9, True),)), Choice(0)]
    editor.set_choices(number, source, choices)
    cpu = ready(build_rom(editor.session))
    ran = note_events(cpu)
    cpu.ram[VEHICLE], cpu.ram[HEIGHT], cpu.ram[WORLD] = 4, 0x10, world
    for on, wanted in (((9,), [5]), ((9, 10), [6]), ((10,), [])):
        cpu.ram[SWITCHES : SWITCHES + 32] = bytes(32)
        for switch in on:
            cpu.ram[SWITCHES + (switch >> 3)] |= 1 << (switch & 7)
        ran.clear()
        cpu.call(CHECK_IN_THE_AIR)
        assert ran == wanted, on


def test_a_tile_and_the_game_can_run_the_same_script(editor):
    """New tiles never get the script of the game. If one has it, either can change alone."""
    source, world = GameTrigger(82), FIRST_WORLD_MAP
    scripts = editor.session.entries("triggerScript")
    assert editor._objects.script_with(scripts[82]) != 82
    tile = the(editor, EventTrigger)
    editor._objects.change(ROOM, tile, records.run_event(tile.raw, 82))
    tile = the(editor, EventTrigger)
    assert len(editor.sharers(world, source)) == len(editor.sharers(ROOM, tile)) == 1
    before = editor.choices(source)
    editor.set_choices(world, source, [Choice(7)], alone=True)
    tile = the(editor, EventTrigger)
    assert tile.script != 82 and editor.choices(tile) == before
    assert editor.choices(source) == (Choice(7),) and not editor.sharers(world, source)
