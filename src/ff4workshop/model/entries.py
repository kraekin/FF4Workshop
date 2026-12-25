"""Splitting a table into entries and joining them back into the same bytes.

A table is a run of blocks. Each entry points at one block, and several entries can share
one. Blocks are kept exactly as found, so an unedited table always joins back unchanged.
"""

from dataclasses import dataclass, replace

from ff4workshop.errors import DataError
from ff4workshop.rom.address import to_cpu, to_offset
from ff4workshop.schema.tables import Pointers, Table

OUTSIDE = -1


@dataclass(frozen=True)
class Entries:
    blocks: tuple[bytes, ...]
    refs: tuple[int, ...]
    """For each entry, the index of its block, or OUTSIDE."""
    lead: bytes = b""
    """Bytes before the first block that no entry points at."""
    outside: tuple[tuple[int, int], ...] = ()
    """Entries that point outside the table, with the file offset they point at."""

    def __len__(self) -> int:
        return len(self.refs)

    def __getitem__(self, index: int) -> bytes:
        ref = self.refs[index]
        return b"" if ref == OUTSIDE else self.blocks[ref]

    def users(self, index: int) -> tuple[int, ...]:
        """Every entry that shares this entry's data, including itself."""
        return tuple(i for i, ref in enumerate(self.refs) if ref == self.refs[index])

    def with_data(self, index: int, data: bytes) -> "Entries":
        """Change an entry's data, for every entry that shares it."""
        ref = self.refs[index]
        if ref == OUTSIDE:
            raise DataError(f"Entry {index} has no data of its own")
        return replace(self, blocks=(*self.blocks[:ref], bytes(data), *self.blocks[ref + 1 :]))

    def separated(self, index: int) -> "Entries":
        """Give an entry its own copy of data it currently shares, or empty data if it has none."""
        if self.refs[index] != OUTSIDE and len(self.users(index)) == 1:
            return self
        refs = list(self.refs)
        refs[index] = len(self.blocks)
        outside = tuple(one for one in self.outside if one[0] != index)
        return replace(self, blocks=(*self.blocks, self[index]), refs=tuple(refs), outside=outside)


def with_more(entries: Entries, count: int, blank: bytes) -> Entries:
    """The entries, followed by some that all hold the same at first."""
    first = len(entries.blocks)
    refs = (*entries.refs, *range(first, first + count))
    return replace(entries, blocks=(*entries.blocks, *(blank,) * count), refs=refs)


def part_of(entries: Entries, first: int, count: int) -> Entries:
    """Some of the entries, with only the data they use."""
    refs = entries.refs[first : first + count]
    used = sorted({ref for ref in refs if ref != OUTSIDE})
    order = {ref: place for place, ref in enumerate(used)} | {OUTSIDE: OUTSIDE}
    return Entries(
        tuple(entries.blocks[ref] for ref in used),
        tuple(order[ref] for ref in refs),
        entries.lead if first == 0 else b"",
        tuple((i - first, at) for i, at in entries.outside if first <= i < first + count),
    )


def read_pointers(rom: bytes, pointers: Pointers) -> list[int]:
    """Return the file offset each pointer refers to."""
    result = []
    for index in range(pointers.count):
        at = pointers.offset + index * pointers.size
        target = pointers.base + int.from_bytes(rom[at : at + pointers.size], "little")
        result.append(to_offset(target) if pointers.cpu else target)
    return result


def write_pointers(pointers: Pointers, targets: list[int], name: str) -> bytes:
    result = bytearray()
    for target in targets:
        value = (to_cpu(target) if pointers.cpu else target) - pointers.base
        if not 0 <= value < 1 << (8 * pointers.size):
            raise DataError(f"{name}: data is too far away for the table's pointers")
        result += value.to_bytes(pointers.size, "little")
    return bytes(result)


def _starts(rom: bytes, table: Table) -> list[int]:
    """Return each entry's start, relative to the table."""
    data = rom[table.offset : table.end]
    if table.pointers:
        return [target - table.offset for target in read_pointers(rom, table.pointers)]
    if table.items:
        return [offset - table.offset for offset, _ in table.items]
    if table.terminator is not None:
        starts = [0]
        starts += [i + 1 for i, value in enumerate(data[:-1]) if value == table.terminator]
        return starts
    if table.item_length:
        return [i * table.item_length for i in range(table.length // table.item_length)]
    return [0]


def split(rom: bytes, table: Table) -> Entries:
    """Read a table's entries from the ROM."""
    if not table.in_rom:
        raise DataError(f"{table.name} is not stored in the ROM")
    data = rom[table.offset : table.end]
    starts = _starts(rom, table)
    if table.most is not None:
        return _with_spare(data, starts, table)
    if len(starts) != table.count:
        raise DataError(f"{table.name}: found {len(starts)} entries, expected {table.count}")
    inside = [start for start in starts if 0 <= start <= len(data)]
    if len(inside) != len(starts) and not table.outside:
        raise DataError(f"{table.name}: an entry starts outside the table")
    lead = data[: min(inside)]
    if table.sequential:
        ends = [*starts[1:], len(data)]
        if starts != sorted(starts):
            raise DataError(f"{table.name}: entries are not in order")
        blocks = [data[start:end] for start, end in zip(starts, ends, strict=True)]
        return Entries(tuple(blocks), tuple(range(len(blocks))), lead)
    unique = sorted(set(inside))
    ends = [*unique[1:], len(data)]
    blocks = [data[start:end] for start, end in zip(unique, ends, strict=True)]
    order = {start: i for i, start in enumerate(unique)}
    refs = tuple(order.get(start, OUTSIDE) for start in starts)
    outside = tuple((i, starts[i] + table.offset) for i, ref in enumerate(refs) if ref == OUTSIDE)
    return Entries(tuple(blocks), refs, lead, outside)


def _with_spare(data: bytes, starts: list[int], table: Table) -> Entries:
    """Entries that follow each other, and then empty ones that are not in the ROM yet."""
    if len(starts) > table.most:
        raise DataError(f"{table.name}: found {len(starts)} entries, the most is {table.most}")
    blocks = [data[a:b] for a, b in zip(starts, [*starts[1:], len(data)], strict=True)]
    blocks += [b""] * (table.most - len(blocks))
    return Entries(tuple(blocks), tuple(range(len(blocks))))


def without_gaps(table: Table, entries: Entries) -> Entries:
    """The entries as they are stored. An empty one before others still needs its end."""
    if table.most is None:
        return entries
    last = max((i for i, block in enumerate(entries.blocks) if block), default=-1)
    end = bytes((table.terminator,))
    blocks = [block or (end if i < last else b"") for i, block in enumerate(entries.blocks)]
    return replace(entries, blocks=tuple(blocks))


def join(table: Table, entries: Entries, offset: int | None = None) -> tuple[bytes, bytes]:
    """Return the table's data and its pointers, for a table placed at offset."""
    offset = table.offset if offset is None else offset
    if table.item_length and not table.pointers:
        for index in range(len(entries)):
            if len(entries[index]) != table.item_length:
                raise DataError(f"{table.name}: entry {index} must stay {table.item_length} bytes")
    if table.items:
        for index, (_, length) in enumerate(table.items):
            if len(entries[index]) != length:
                raise DataError(f"{table.name}: entry {index} must stay {length} bytes")
    if table.kind != "array" and len(entries[0]) != table.length:
        raise DataError(f"{table.name} must stay {table.length} bytes")
    entries = without_gaps(table, entries)
    data = bytearray(entries.lead)
    positions = []
    for block in entries.blocks:
        positions.append(offset + len(data))
        data += block
    pointers = b""
    if table.pointers:
        fixed = dict(entries.outside)
        targets = [
            fixed[i] if ref == OUTSIDE else positions[ref] for i, ref in enumerate(entries.refs)
        ]
        pointers = write_pointers(table.pointers, targets, table.name)
    return bytes(data), pointers
