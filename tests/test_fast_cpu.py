"""The fast processor does exactly the same as the plain one."""

import random

import pytest

from ff4workshop.errors import SimulationError
from ff4workshop.project.session import Session
from ff4workshop.services.animations.stage import Scene, Stage
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.testing import Testing
from ff4workshop.simulator.console import Console
from ff4workshop.simulator.cpu import SIZES, Cpu
from ff4workshop.simulator.fast import FastCpu
from ff4workshop.simulator.instructions import D, M, X
from ff4workshop.simulator.opcodes import OPCODES
from ff4workshop.simulator.trace import BRANCHES, can_translate_name

REGISTERS = ("a", "x", "y", "d", "db", "s", "p", "e", "pb", "pc", "_since_nmi", "_line_done")
MEMORY = ("ram", "sram", "io", "vram", "colours", "sprites", "fixed_colour")
START, END, SIZE = 0x8100, 0x9F00, 0x20000
_JUMPS = frozenset("jmp jml jsr jsl rts rtl bra brl".split())
_PLAIN = [
    code for code, (name, mode) in enumerate(OPCODES)
    if can_translate_name(name) and name not in (*BRANCHES, *_JUMPS) and mode != "sriy"
]  # fmt: skip

_BRANCHES = [code for code, (name, _) in enumerate(OPCODES) if name in BRANCHES]


def same(one: Cpu, two: Cpu, *, time: bool = True) -> list[str]:
    names = [*REGISTERS, *MEMORY, *(["count"] if time else [])]
    return [name for name in names if getattr(one, name) != getattr(two, name)]


# Made-up programs


def _operand(rng: random.Random, mode: str, name: str, flags: int) -> bytes:
    if mode in ("immm", "immx"):
        size = 1 if flags & (M if mode == "immm" else X) else 2
        return rng.randbytes(size)
    size = SIZES.get(mode, 1)
    if name in ("rep", "sep"):
        return bytes((rng.randrange(256) & ~D,))
    if mode in ("abs", "absx", "absy") and name != "pea":
        return rng.randrange(0x1D00).to_bytes(2, "little")
    if mode in ("long", "longx"):
        return (0x7E0000 + rng.randrange(0x1F000)).to_bytes(3, "little")
    return rng.randbytes(size)


def made_up(rng: random.Random) -> bytes:
    """A loop that does all kinds of things, with branches that skip a little."""
    code, flags = bytearray(), M | X
    code += bytes((0xE2, M | X))
    for _ in range(rng.randrange(6, 60)):
        opcode = rng.choice(_PLAIN)
        name, mode = OPCODES[opcode]
        if name == "plb":
            continue
        data = _operand(rng, mode, name, flags)
        if name in ("rep", "sep"):
            flags = flags & ~data[0] if name == "rep" else flags | data[0] & (M | X)
        elif rng.random() < 0.2:
            code += bytes((rng.choice(_BRANCHES), 1 + len(data)))
        code += bytes((opcode, *data))
    code += bytes((0x4C, START & 0xFF, START >> 8))
    rom = bytearray(rng.randbytes(SIZE))
    rom[START - 0x8000 : START - 0x8000 + len(code)] = code
    rom[0x7FEA:0x7FEC] = END.to_bytes(2, "little")
    rom[END - 0x8000] = 0x40  # The interrupt only comes back.
    return bytes(rom)


@pytest.mark.parametrize("part", range(4))
def test_made_up_programs(part):
    done = set()
    for number in range(100):
        rng = random.Random(part * 1000 + number)
        rom, ram = made_up(rng), rng.randbytes(0x20000)
        pair = Cpu(rom), FastCpu(rom)
        registers = {name: rng.randrange(0x10000) for name in ("a", "x", "y")}
        direct, bank = rng.choice((0, 0, 0x600, rng.randrange(0x1000))), rng.choice((0, 0x7E, 0x7F))
        for cpu in pair:
            cpu.ram[:] = ram
            cpu.e, cpu.p, cpu.s, cpu.d, cpu.db = False, 0, 0x1FFF, direct, bank
            cpu.pb, cpu.pc = 0, START
            cpu.io[0x4200] = 0x80
            for name, value in registers.items():
                setattr(cpu, name, value)
        plain, fast = pair
        for _ in range(12):
            try:
                fast.go(frozenset(), 1500)
            except SimulationError:
                with pytest.raises(SimulationError):
                    plain.go(frozenset(), 5000)
                break
            # The fast one stops between two runs, so the plain one goes as far.
            while plain.count < fast.count:
                plain.step()
            assert not same(plain, fast), number
        for trace in fast._traces.values():
            done |= {op.name for op in trace.ops}
    assert len(done) > 60


def test_a_loop_that_waits():
    """It is passed over at once, and still ends at the same instruction."""
    rom = bytearray(SIZE)
    # Wait for the interrupt to count up $10, then clear it and wait again.
    rom[0x100:0x10A] = bytes.fromhex("A5 10 F0 FC 64 10 E8 4C 00 81".replace(" ", ""))
    rom[0x1F00:0x1F03] = bytes.fromhex("E6 10 40")
    rom[0x7FEA:0x7FEC] = END.to_bytes(2, "little")
    pair = Cpu(bytes(rom)), FastCpu(bytes(rom))
    for cpu in pair:
        cpu.e, cpu.p, cpu.pc = False, M | X, START
        cpu.io[0x4200] = 0x80
    plain, fast = pair
    assert not fast.go(frozenset(), 200_000)
    while plain.count < fast.count:
        plain.step()
    assert not same(plain, fast) and fast.x == 200_000 // Cpu.NMI_EVERY


def test_it_stops_inside_a_run():
    """At hooks and at places to stop, also if they are new."""
    rom = bytearray(SIZE)
    rom[0x100:0x108] = bytes.fromhex("E8 C8 1A EA EA 4C 00 81".replace(" ", ""))
    cpu, seen = FastCpu(bytes(rom)), []
    cpu.e, cpu.p, cpu.pc = False, 0, START
    cpu.go(frozenset(), 2000)
    assert cpu._works
    cpu.hooks[START + 2] = lambda cpu: seen.append(cpu.x)
    assert cpu.go(frozenset((START + 3,)), 100) and cpu.pc == START + 3
    assert seen == [cpu.x]


def test_another_program_is_translated_again():
    rom = bytearray(SIZE)
    rom[0x100:0x104] = bytes.fromhex("E84C0081")
    cpu = FastCpu(bytes(rom))
    cpu.e, cpu.p, cpu.pc = False, 0, START
    cpu.go(frozenset((START,)), 0)
    cpu.go(frozenset(), 1000)
    assert cpu._works and cpu.x > 400
    rom[0x200] ^= 0xFF
    cpu.change_rom(bytes(rom))
    assert cpu._works
    rom[0x100] = 0xCA
    cpu.change_rom(bytes(rom))
    assert not cpu._works
    before = cpu.x
    cpu.go(frozenset(), 100)
    assert cpu.x < before


class ByteByByte(Console):
    def _run_of_bytes(self, bank, source, size):
        return None


@pytest.mark.parametrize("number", range(200))
def test_copies_at_once(number):
    """The same as a byte after the other, also where it does not fit."""
    rng = random.Random(number)
    rom, ram = rng.randbytes(SIZE), rng.randbytes(0x20000)
    pair = Console(rom), ByteByByte(rom)
    bank = rng.choice((0, 1, 0x7E, 0x7F, 0x81))
    source = rng.randrange(0x1000) if bank < 0x7E and rng.random() < 0.3 else rng.randrange(0x8000,
        0x10000)  # fmt: skip
    size = rng.choice((1, 32, 512, 544, 2048, 4096))
    place, mode, still = rng.randrange(0x10000), rng.choice((0, 1, 2)), rng.choice((0, 0, 8))
    target = rng.choice((0x04, 0x18, 0x22, 0x80))
    for console in pair:
        console.ram[:] = ram
        for low, value in (
            (0x2115, 0x80 if number % 7 else 0x81), (0x2116, place & 0xFF),
            (0x2117, place >> 8), (0x2121, 0 if number % 3 else 200), (0x2102, number % 2 * 8),
            (0x2103, 0), (0x2181, 0), (0x2182, place >> 8), (0x2183, number % 2),
            (0x4300, mode | still), (0x4301, target), (0x4302, source & 0xFF),
            (0x4303, source >> 8), (0x4304, bank), (0x4305, size & 0xFF), (0x4306, size >> 8),
            (0x420B, 1),
        ):  # fmt: skip
            console.write(low, value)
    one, two = pair
    for name in (*MEMORY, "changed_video", "_colour_at", "_wram"):
        assert getattr(one, name) == getattr(two, name), name
    assert one._sprite_at == two._sprite_at


# The game


@pytest.fixture(scope="module")
def stages(rom):
    maps = Maps(Session.new(rom, "Test"))
    return [Stage(Testing(maps, Events(maps)), kind) for kind in (Cpu, FastCpu)]


@pytest.mark.parametrize(
    "scene",
    [
        Scene.attack(29, casting=0xC3),
        Scene.attack(48, everyone=True),
        Scene.attack(35, from_monster=True, at_monsters=False),
        Scene.attack(77, casting=0xC4, everyone=True),
        Scene.weapon(0x30),
        Scene.item(0xCE, at_monsters=False),
    ],
)
def test_the_game_shows_the_same(stages, scene):
    """Every screen, and everything in the memory at the end."""
    rom = stages[0].build()[0]
    plain, fast = (list(stage.play(rom, scene)) for stage in stages)
    assert len(plain) > 40 and plain == fast
    assert not same(stages[0]._cpu, stages[1]._cpu, time=False)
