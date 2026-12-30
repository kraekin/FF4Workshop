"""The new steps, weather and screen changes, run with the game's own code."""

import pytest
from test_events_game import SWITCHES, editor, put, run_now, switch, the

from ff4workshop.model.maps import EventTrigger

__all__ = ["editor"]
COUNTERS = 0x14A0
ITEMS, GP = 0x1440, 0x16A0
STEP = 0x00DF7E


def run(editor, data: str, before=None):
    """Run the steps, after a change of the memory."""
    put(editor, the(editor, EventTrigger), data)

    def change(cpu):
        if before:
            before(cpu)
            cpu.hooks.pop(STEP, None)

    return run_now(editor, (STEP, change) if before else None)


def decided(editor, test: str, before=None) -> bool:
    """Whether an "if" takes its first side. Switch 200 comes on there, and 201 otherwise."""
    cpu = run(
        editor,
        f"FC 01 {test} 00 00 F2 C8 FC 02 00 00 F2 C9 FC 03 F2 CA FF",
        before,
    )
    first, second, after = (switch(cpu, number) for number in (200, 201, 202))
    assert after and first != second
    return bool(first)


@pytest.mark.parametrize("no", [False, True])
@pytest.mark.parametrize("on", [False, True])
def test_if_looks_at_a_switch(editor, on, no):
    def turn(cpu):
        cpu.ram[SWITCHES + (173 >> 3)] |= on << (173 & 7)

    assert decided(editor, f"{0x80 * no:02X} AD 00", turn) == (on != no)


@pytest.mark.parametrize(
    ("test", "wanted"),
    [
        ("01 CE 00", True), ("01 E1 00", False), ("81 E1 00", True),
        ("02 74 0B", True), ("02 75 0B", False), ("82 75 0B", True), ("02 00 00", True),
        ("03 01 00", True), ("03 02 00", True), ("03 0E 00", True), ("03 15 00", False),
        ("04 64 00", True), ("04 00 00", False),
        ("05 05 07", True), ("05 05 08", False), ("85 05 08", True),
        ("06 05 07", True), ("06 05 06", False),
    ],
)  # fmt: skip
def test_if_looks_at_everything_else(editor, test, wanted):
    def prepare(cpu):
        cpu.ram[ITEMS : ITEMS + 96] = bytes((0xCE, 3)) + bytes(94)
        cpu.ram[GP : GP + 3] = (152_499).to_bytes(3, "little")
        cpu.ram[COUNTERS + 5] = 7

    assert decided(editor, test, prepare) == wanted


def test_ifs_inside_of_each_other_and_without_otherwise(editor):
    cpu = run(
        editor,
        "F2 C8 FC 01 00 C8 00 00 00 FC 01 80 C8 00 00 00 F2 C9 FC 02 00 00 F2 CA FC 03 "
        "F2 CB FC 03 FC 01 80 C8 00 00 00 F2 CC FC 04 FC 03 F2 CD FC 04 F2 CE FF",
    )
    on = [number for number in range(200, 207) if switch(cpu, number)]
    assert on == [200, 202, 203, 205]


def test_a_long_side_is_skipped(editor):
    many = "F2 CF " * 200
    cpu = run(editor, f"FC 01 04 00 00 00 00 {many} FC 02 00 00 F2 C8 FC 03 F2 C9 FF")
    assert [switch(cpu, n) for n in (200, 201, 207)] == [1, 1, 0]


def test_an_event_runs_others_and_goes_on(editor):
    inner, middle = editor.new_event(), None
    codec = editor.events.codec
    from ff4workshop.model.scripts import EventScript

    def make(event, data):
        editor.store(event, EventScript.parse(codec, bytes.fromhex(data)), "Test")

    make(inner, "FC 06 01 03 01 E9 01 FC 04 F2 CF FF")
    middle = editor.new_event()
    call = f"FC 05 {inner % 256:02X} {inner >> 8:02X}"
    make(middle, f"{call} {call} C1 F2 C9 FF")
    cpu = run(editor, f"FC 05 {middle % 256:02X} {middle >> 8:02X} C2 F2 C8 FF")
    assert cpu.ram[COUNTERS + 3] == 2
    assert [switch(cpu, n) for n in (200, 201, 207)] == [1, 1, 0]
    assert (cpu.ram[0x1706], cpu.ram[0x1707]) == (4, 5)


def test_an_event_that_runs_itself_ends(editor):
    event = put(editor, the(editor, EventTrigger), "FF")
    from ff4workshop.model.scripts import EventScript

    data = bytes.fromhex(f"FC 06 01 00 01 FC 05 {event % 256:02X} {event >> 8:02X} F2 C8 FF")
    editor.store(event, EventScript.parse(editor.events.codec, data), "Test")
    cpu = run_now(editor)
    assert cpu.ram[COUNTERS] == 9 and switch(cpu, 200)


def test_counters(editor):
    cpu = run(
        editor,
        "FC 06 00 00 05 FC 06 01 00 03 FC 06 02 00 01 FC 06 01 3F FE FC 06 01 3F 09 "
        "FC 06 00 02 04 FC 06 02 02 09 FF",
    )
    assert [cpu.ram[COUNTERS + n] for n in (0, 2, 63)] == [7, 0, 254]
