"""Where an instruction in a translated run finds its data.

Most of it is in work RAM or in the ROM. When that is certain, or a short check can tell, the
function reads the memory itself. It asks the console for the rest, such as the hardware.
"""

from dataclasses import dataclass, replace
from typing import Protocol

from ff4workshop.simulator.console import WORK_RAM
from ff4workshop.simulator.trace import Op, Trace

_LOW_RAM, _ALL_RAM = 0x2000, 0x20000


class Writer(Protocol):
    def add(self, line: str) -> None: ...

    def let(self, value: str) -> str: ...


@dataclass(frozen=True)
class Place:
    """Some bytes, in the words of the function."""

    writer: Writer
    address: str
    """For the console."""
    memory: str = ""
    """The variable with the memory it is probably in: ram or rom."""
    at: str = ""
    """The place in that memory."""
    check: str = ""
    """What has to be true for that. Empty if it always is."""
    value: str = ""
    """What the instruction itself gives."""

    def load(self, narrow: int) -> str:
        if self.value:
            return self.value
        if not self.memory:
            return self.writer.let(self._asked(narrow))
        memory, at = self.memory, self.at
        near = f"{memory}[{at}]" if narrow else f"{memory}[{at}] | {memory}[{at} + 1] << 8"
        return self.writer.let(
            f"{near} if {self.check} else {self._asked(narrow)}" if self.check else near
        )

    def _asked(self, narrow: int) -> str:
        return f"cpu.{'read' if narrow else '_word'}({self.address})"

    def store(self, value: str, narrow: int) -> None:
        """Write a value, which may be a register that is as wide as the data."""
        add = self.writer.add
        far = f"cpu.write({self.address}, {value} & 255)"
        if not narrow:
            far += f"; cpu.write({self.address} + 1 & 16777215, {value} >> 8)"
        if self.memory != "ram":
            add(far)
            return
        near = f"ram[{self.at}] = {value}" if narrow else (
            f"ram[{self.at}] = {value} & 255; ram[{self.at} + 1] = {value} >> 8"
        )  # fmt: skip
        if self.check:
            add(f"if {self.check}: {near}")
            add(f"else: {far}")
        else:
            add(near)


class Finder:
    def __init__(self, trace: Trace, rom_size: int, writer: Writer) -> None:
        self._bank, self._direct = trace.data_bank, trace.direct
        self._rom_size, self._writer = rom_size, writer

    def is_memory(self, op: Op) -> bool:
        """Whether an instruction only reads itself, or memory at a known place."""
        if op.mode in ("abs", "long", "dp") and op.name not in ("jmp", "jml"):
            return bool(self.find(op).memory)
        return op.mode in ("-", "rel", "rell", "immm", "immx", "abs", "long")

    def find(self, op: Op) -> Place:
        mode, bank = op.mode, self._bank << 16
        if mode in ("immm", "immx"):
            return Place(self._writer, "", value=str(op.operand))
        if mode in ("abs", "long"):
            return self._fixed(op.operand | (bank if mode == "abs" else 0))
        if mode == "dp":
            return self._fixed(self._direct + op.operand & 0xFFFF)
        if mode in ("absx", "absy", "longx"):
            base = op.operand | (0 if mode == "longx" else bank)
            return self._moving(base, "y" if mode == "absy" else "x", op.narrow_x)
        if mode in ("dpx", "dpy"):
            return self._in_direct(op.operand, mode[-1], op.narrow_x)
        if mode == "sr":
            at = self._writer.let(f"s + {op.operand} & 65535")
            return Place(self._writer, at, "ram", at, f"{at} < {_LOW_RAM - 1}")
        return self._through(op)

    def target(self, op: Op) -> str:
        """Where a jump through a pointer goes to."""
        if op.mode == "indx":
            return f"cpu._word({op.bank << 16} | {op.operand} + x & 65535)"
        return f"cpu.{'_long' if op.mode == 'indl' else '_word'}({op.operand})"

    # Kinds of places

    def _fixed(self, address: int) -> Place:
        plain = Place(self._writer, str(address))
        bank, low = address >> 16, address & 0xFFFF
        if low == 0xFFFF:
            return plain  # The second byte of a word is somewhere else.
        if bank in (0x7E, 0x7F):
            return replace(plain, memory="ram", at=str(address - WORK_RAM))
        if low >= 0x8000:
            return replace(plain, memory="rom", at=str(self._in_rom(address)))
        if low < _LOW_RAM - 1 and not bank & 0x40:
            return replace(plain, memory="ram", at=str(low))
        return plain

    def _in_rom(self, address: int) -> int:
        return ((address >> 16 & 0x7F) << 15 | address & 0x7FFF) % self._rom_size

    def _moving(self, base: int, register: str, narrow: int) -> Place:
        """At a known address plus an index."""
        plain = Place(self._writer, f"({base} + {register} & 16777215)")
        bank, low, most = base >> 16, base & 0xFFFF, 0xFF if narrow else 0xFFFF
        if bank in (0x7E, 0x7F):
            at = base - WORK_RAM
            return self._ram(plain, f"{at} + {register}", _ALL_RAM, at + most)
        if low >= 0x8000:
            check = "" if low + most < 0xFFFF else f"{register} < {0xFFFF - low}"
            return replace(plain, memory="rom", at=f"{self._in_rom(base)} + {register}",
                           check=check)  # fmt: skip
        if low < _LOW_RAM and not bank & 0x40:
            return self._ram(plain, f"{low} + {register}", _LOW_RAM, low + most)
        return plain

    def _in_direct(self, operand: int, register: str, narrow: int) -> Place:
        base = self._direct + operand & 0xFFFF
        plain = Place(self._writer, f"({base} + {register} & 65535)")
        if base >= _LOW_RAM:
            return plain
        return self._ram(plain, f"{base} + {register}", _LOW_RAM, base + (
            0xFF if narrow else 0xFFFF))  # fmt: skip

    def _ram(self, place: Place, at: str, end: int, most: int) -> Place:
        """In RAM, if it is before an end that it may or may not reach."""
        if most + 1 < end:
            return replace(place, memory="ram", at=at)
        name = self._writer.let(at)
        return replace(place, memory="ram", at=name, check=f"{name} < {end - 1}")

    def _through(self, op: Op) -> Place:
        """At a place that a pointer in memory says."""
        mode, writer = op.mode, self._writer
        pointer = self._in_direct(op.operand, "x", op.narrow_x) if mode == "dxi" else (
            self._fixed(self._direct + op.operand & 0xFFFF)
        )  # fmt: skip
        index = " + y" if mode in ("diy", "dily") else ""
        if mode in ("dil", "dily"):
            known = pointer.memory == "ram" and int(pointer.at) + 2 < _LOW_RAM
            start = f"cpu._long({pointer.address})" if not known else (
                f"(ram[{pointer.at}] | ram[{pointer.at} + 1] << 8 | ram[{pointer.at} + 2] << 16)"
            )  # fmt: skip
            at = writer.let(start + index)
            return Place(writer, f"({at} & 16777215)", "ram", f"{at} - {WORK_RAM}",
                         f"{WORK_RAM} <= {at} < {WORK_RAM + _ALL_RAM - 1}")  # fmt: skip
        word = pointer.load(0)
        bank = self._bank
        if bank in (0x7E, 0x7F):
            at = writer.let(f"{(bank << 16) - WORK_RAM} + {word}{index}")
            return Place(writer, f"({at} + {WORK_RAM} & 16777215)", "ram", at,
                         f"{at} < {_ALL_RAM - 1}")  # fmt: skip
        at = writer.let(f"{word}{index}")
        address = f"({bank << 16} + {at} & 16777215)"
        if bank & 0x40:
            return Place(writer, address)
        return Place(writer, address, "ram", at, f"{at} < {_LOW_RAM - 1}")
