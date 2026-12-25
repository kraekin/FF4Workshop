"""Finding a run of instructions that translate.py can turn into one Python function.

A run begins at one place and goes on through jumps, calls and branches that are not taken, for
as long as it is certain which instruction comes next.
"""

from collections.abc import Container
from dataclasses import dataclass

from ff4workshop.simulator.console import signed
from ff4workshop.simulator.cpu import SIZES, Cpu
from ff4workshop.simulator.instructions import D, M, X
from ff4workshop.simulator.opcodes import OPCODES

MOST = 48
"""Instructions in one run."""
BRANCHES = ("bpl", "bmi", "bvc", "bvs", "bcc", "bcs", "bne", "beq")
_LEFT_OUT = frozenset(("brk", "cop", "wdm", "wai", "stp", "sed", "xce", "mvn", "mvp", "plp", "rti",
                       "per", "pei"))  # fmt: skip
"""Rare, or it is not known what comes after them. The simulator does these by itself."""
_LAST = frozenset(("rts", "rtl", "plb", "tcd", "pld"))
"""After these, the next instruction or where it finds its data is only known when it runs."""
_TIMING = range(0x4200, 0x4210)
"""Hardware that decides when interrupts come, and copies data."""
_BUTTONS = 0x4218
"""What this gives depends on the time."""
_STORES = ("sta", "stx", "sty", "stz")


@dataclass(frozen=True)
class Op:
    name: str
    mode: str
    operand: int
    """The value itself, the address, or where a branch goes to."""
    bank: int
    after: int
    """Where the next instruction in the ROM is."""
    narrow_a: int
    narrow_x: int
    back: int | None = None
    """For a return: where the call in this run came from."""


@dataclass(frozen=True)
class Trace:
    bank: int
    start: int
    narrow_a: int
    narrow_x: int
    data_bank: int
    direct: int
    ops: tuple[Op, ...]
    places: frozenset[int]
    code: tuple[tuple[int, bytes], ...]
    """Where in the ROM the instructions are, and what they are."""
    sets_time: bool
    """Whether the last instruction may change when interrupts come."""
    end: tuple[int, int] | None
    """Where it goes on. None if the last instruction decides that."""


def _decode(cpu: Cpu, bank: int, pc: int, flags: int) -> tuple[Op, bytes]:
    name, mode = OPCODES[cpu.read(bank << 16 | pc)]
    if mode in ("immm", "immx"):
        size = 1 if flags & (M if mode == "immm" else X) else 2
    else:
        size = SIZES.get(mode, 1)
    code = bytes(cpu.read(bank << 16 | pc + i & 0xFFFF) for i in range(1 + size))
    after = pc + 1 + size & 0xFFFF
    operand = int.from_bytes(code[1:], "little")
    if mode in ("rel", "rell"):
        operand = after + signed(operand, 8 * size) & 0xFFFF
    return Op(name, mode, operand, bank, after, flags & M, flags & X), code


def can_translate_name(name: str) -> bool:
    return name not in _LEFT_OUT


def _can_translate(op: Op) -> bool:
    if not can_translate_name(op.name) or op.mode == "sriy":
        return False
    if op.name in ("rep", "sep") and op.operand & D:
        return False
    return not (op.mode == "abs" and op.operand in (_BUTTONS - 1, _BUTTONS))


def find_trace(cpu: Cpu, breaks: Container[int]) -> Trace | None:
    """The run that begins where the processor is. It never runs into one of the breaks."""
    bank, pc, flags = cpu.pb, cpu.pc, cpu.p & (M | X)
    start = bank << 16 | pc
    ops: list[Op] = []
    places: set[int] = set()
    code: list[tuple[int, bytes]] = []
    calls: list[tuple[int, int, str]] = []
    sets_time, end = False, (bank, pc)
    while len(ops) < MOST and pc >= 0x8000 and bank < 0x7E:
        place = bank << 16 | pc
        if place in places or ops and place in breaks:
            break
        op, data = _decode(cpu, bank, pc, flags)
        if not _can_translate(op) or op.after < pc:
            break
        name, mode, operand = op.name, op.mode, op.operand
        if name in ("rts", "rtl") and calls and calls[-1][2] == name:
            bank, pc, _ = calls.pop()
            op = Op(name, mode, bank << 16 | pc, op.bank, op.after, op.narrow_a, op.narrow_x, pc)
        elif name in _LAST or name in ("jmp", "jml", "jsr") and mode not in ("abs", "long"):
            ops.append(op)
            places.add(place)
            code.append((place, data))
            end = (bank, op.after) if name in ("plb", "tcd", "pld") else None
            break
        elif name in ("bra", "brl", "jmp"):
            pc = operand
        elif name == "jml":
            bank, pc = operand >> 16, operand & 0xFFFF
        elif name == "jsr":
            calls.append((bank, op.after, "rts"))
            pc = operand
        elif name == "jsl":
            calls.append((bank, op.after, "rtl"))
            bank, pc = operand >> 16, operand & 0xFFFF
        else:
            pc = op.after
            if name == "rep":
                flags &= ~operand
            elif name == "sep":
                flags |= operand & (M | X)
        ops.append(op)
        places.add(place)
        code.append((place, data))
        end = bank, pc
        sets_time = name in _STORES and mode.startswith("abs") and operand in _TIMING
        if sets_time:
            break
    if not ops:
        return None
    return Trace(
        start >> 16, start & 0xFFFF, cpu.p & M, cpu.p & X, cpu.db, cpu.d, tuple(ops),
        frozenset(places), tuple(code), sets_time, end,
    )  # fmt: skip
