"""Every event command that the game knows, compared with the editor."""

import pytest
from cpu import Cpu
from test_testing import RUN_EVENT

from ff4workshop.codecs.extras import EXTRA
from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.model.scripts import ENDLESS_SOUNDS, SOUNDS
from ff4workshop.project.session import Session
from ff4workshop.services.step_kinds import KINDS, kind_of

STEP_RUNNER = 0x00E01A
STEP, REST = 0x09D5, 0x09D3
"""Where the game puts the step it runs, and where the next one begins."""
FIRST, REPEAT, UNUSED, END = 0xD0, 0xEB, 0xFC, 0xFF
SOUND_POINTERS = 0xFD00


@pytest.fixture(scope="module")
def codec(rom) -> ScriptCodec:
    return ScriptCodec(Session.new(rom, "Test").schema, "event")


def commands_of(rom) -> dict[int, int]:
    """The game's own table: the code for each command."""
    # sbc #$D0, stz $3E, asl, rol $3E, sta $3D, ldx $3D, lda table,x
    at = rom.data.find(bytes.fromhex("E9D0643E0A263E853DA63DBD"), 0, 0x8000) + 12
    table = int.from_bytes(rom.data[at : at + 2], "little") - 0x8000
    return {
        value: int.from_bytes(rom.data[table + 2 * i : table + 2 * i + 2], "little")
        for i, value in enumerate(range(FIRST, END))
    }


def test_every_command_can_be_added(rom, codec):
    """What the game has code for has a form, and nothing else does."""
    known = commands_of(rom)
    assert {value for value, code in known.items() if not code} == {REPEAT, UNUSED}
    for value, code in known.items():
        if code:
            kind = kind_of(codec.command_at(bytes((value, 0, 0, 0, 0, END)), 0))
            assert kind in KINDS, hex(value)
    for value in range(FIRST):
        assert kind_of(codec.command_at(bytes((value, END)), 0)).id == "action"


def read_step(rom, old: bytes, data: bytes) -> tuple[bytes, int]:
    """Let the game read one step. Gives what it will run, and how much it read."""
    changed = bytearray(rom.data)
    at = changed.find(old)
    changed[at : at + len(data)] = data
    cpu = Cpu(bytes(changed))
    cpu.e, cpu.p, cpu.d, cpu.a = False, 0x20, 0x600, 16
    cpu.pc = RUN_EVENT
    begins = []
    cpu.hooks[RUN_EVENT + 0x1B] = lambda cpu: begins or begins.append(cpu._word(0x7E0000 | REST))
    cpu.run(STEP_RUNNER)
    size = cpu._word(0x7E0000 | REST) - begins[0]
    step = cpu.ram[STEP : STEP + 70]
    return bytes(step[: step.index(END)]), size


def test_every_command_is_as_long_as_the_game_reads(rom, codec):
    old = Session.new(rom, "Test").entries("eventScript")[16]
    for value in (0x00, 0xB7, 0xC0, 0xCF, *commands_of(rom)):
        data = bytes((value, 2, 0x31, 0x32, 0x33, 0x34, 0x35))
        if value == EXTRA:
            continue  # Only the patch gives it a meaning. test_extras_game.py runs that.
        if value == REPEAT:
            data = bytes((REPEAT, 2, 3, 0xC0, 0xC1, 0x05, 0xD1))
            assert read_step(rom, old, data) == (data[3:6], 6)
            continue
        command = codec.command_at(data, 0)
        assert read_step(rom, old, data) == (command.data, len(command.data)), hex(value)


def sound_memory(rom) -> bytearray:
    """The memory of the sound chip after the game has filled it."""
    volume = bytes.fromhex("F2000078DC0DDB05DD00")  # the first sound of the menus, at $1900
    at = rom.data.find(volume) - 0x1100 - 4
    memory = bytearray(0x10000)
    while size := int.from_bytes(rom.data[at : at + 2], "little"):
        target = int.from_bytes(rom.data[at + 2 : at + 4], "little")
        memory[target : target + size] = rom.data[at + 4 : at + 4 + size]
        at += 4 + size
    return memory


def goes_on(memory: bytearray, at: int) -> bool:
    """Whether a channel of a sound comes back to where it was. ($0C75 in the sound chip)"""
    lengths, loops, jumped = memory[0x1849 : 0x1849 + 0x2E], [], set()
    while True:
        value = memory[at]
        if value < 0xD2:
            at += 1
            continue
        argument, after = memory[at + 1], at + 1 + lengths[value - 0xD2]
        if value == 0xE0:
            loops.append([after, argument + 1 if argument else 0])
        elif value == 0xF0:
            if not loops[-1][1]:
                return True
            loops[-1][1] -= 1
            after = loops[-1][0] if loops[-1][1] else after
            if not loops[-1][1]:
                loops.pop()
        elif value == 0xF4:
            after = argument | memory[at + 2] << 8
            if after in jumped:
                return True
            jumped.add(after)
        elif value in (0xF1, 0xF7) or value >= 0xF8:
            return False
        else:
            assert value not in (0xF5, 0xF6), "No sound uses these"
        at = after


def test_which_sounds_never_end(rom):
    memory, endless = sound_memory(rom), set()
    starts = [
        int.from_bytes(memory[at : at + 2], "little")
        for at in range(SOUND_POINTERS, SOUND_POINTERS + 4 * SOUNDS, 2)
    ]
    for index, (start, after) in enumerate(zip(starts, starts[1:], strict=False)):
        # A channel is silent if the next one starts at the same place.
        if start != after and goes_on(memory, start):
            endless.add(index // 2)
    assert endless == ENDLESS_SOUNDS
    assert starts[0] == starts[1] == starts[2], "Sound 0 has nothing to play"
