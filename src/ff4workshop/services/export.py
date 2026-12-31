"""Building an edited ROM.

The build starts from the clean ROM, writes only the tables that changed, then reads them
back from the finished ROM and compares them with the project. In an expanded ROM all the
tables that can grow are written, because they all have new places.
"""

from dataclasses import dataclass, replace
from pathlib import Path

from ff4workshop.errors import DataError, ExportError
from ff4workshop.model.entries import Entries, join, part_of, read_pointers, split, without_gaps
from ff4workshop.model.own_pictures import picture_place
from ff4workshop.patches import load_patch
from ff4workshop.project.files import is_same_file, write_atomic
from ff4workshop.project.session import Session
from ff4workshop.rom.address import to_cpu
from ff4workshop.rom.checksum import (
    CHECKSUM,
    SIZE_2MB,
    SIZE_3MB,
    SIZE_BYTE,
    checksum_bytes,
    has_valid_checksum,
)
from ff4workshop.rom.space import (
    EXPANDED_SIZE,
    IN_CODE,
    LARGE_SIZE,
    MOVED,
    MOVED_TABLES,
    OWN_PICTURE,
    WAYS_BACK,
    Part,
    Pool,
    pool_of,
    pools,
)
from ff4workshop.schema.tables import Table
from ff4workshop.services.bps import apply_patch, create_patch
from ff4workshop.services.cutscenes.exporting import (
    CUTSCENE_ROOM,
    cutscene_bytes,
    cutscene_data,
)
from ff4workshop.services.cutscenes.setting_list import values_of
from ff4workshop.services.data.item_rules import rule_changes
from ff4workshop.services.data.joining import member_changes
from ff4workshop.services.data.summons import summon_changes
from ff4workshop.services.extras import extra_bytes, extra_data
from ff4workshop.services.own_data import graphics_data, room_taken
from ff4workshop.services.own_graphics import has_own_graphics
from ff4workshop.services.sound.placing import sound_changes
from ff4workshop.services.ways_out import remembered_table

_FILLER = 0xFF


@dataclass(frozen=True)
class PoolUse:
    name: str
    used: int
    size: int

    @property
    def free(self) -> int:
        return self.size - self.used


class _Writer:
    """Writes to a copy of the ROM, and refuses to write the same place twice."""

    def __init__(self, data: bytes) -> None:
        self.data = bytearray(data)
        self._written: list[tuple[int, int, str]] = []

    def write(self, offset: int, data: bytes, name: str) -> None:
        end = offset + len(data)
        if not 0 <= offset <= end <= len(self.data):
            raise ExportError(f"{name} does not fit in the ROM")
        for start, stop, other in self._written:
            if offset < stop and start < end:
                raise ExportError(f"{name} would overwrite {other}")
        self._written.append((offset, end, name))
        self.data[offset:end] = data

    def blank(self, start: int, end: int) -> None:
        """Empty a place that nothing uses any more, so that something else can go there."""
        for first, stop, other in self._written:
            if start < stop and first < end:
                raise ExportError(f"{other} is in a place that should become free")
        self.data[start:end] = bytes([_FILLER]) * (end - start)


def pool_use(session: Session, pool: Pool, expanded: bool | None = None) -> PoolUse:
    used = 0
    for part in pool.parts:
        entries = _entries(session, part, expanded)
        used += len(entries.lead) + sum(map(len, entries.blocks))
    return PoolUse(pool.name, used, pool.end - _start(session, pool))


def space_report(session: Session, expanded: bool | None = None) -> list[PoolUse]:
    """The room in each pool, now or if the ROM were the other size."""
    expanded = session.expanded if expanded is None else expanded
    report = [
        pool_use(session, pool, expanded)
        for pool in pools(expanded)
        if pool.tables[0] not in MOVED_TABLES
    ]
    more = (
        [PoolUse("Cutscenes", cutscene_bytes(session), CUTSCENE_ROOM)]
        if expanded
        else _only_expanded(session)
    )
    if expanded and has_own_graphics(session):
        more += [PoolUse(*taken) for taken in room_taken(session)]
    return [*report, *more]


_MORE = {
    "moreEvents": "Events from 256 on",
    "moreAnimationScripts": "Animations from 79 on",
    "moreAnimationFrames": "Pictures of animations from 361 on",
    "moreSamples": "Instruments from 23 on",
    "monsterOwnGraphics": "Monsters' own pictures",
    "cutscenes": "Cutscenes",
}
"""Tables that only the expanded ROM has room for."""


def _only_expanded(session: Session) -> list[PoolUse]:
    """What needs the expanded ROM, if there is any."""
    result = []
    for key, name in _MORE.items():
        blank = session.table(key).blank
        size = sum(len(block) for block in session.entries(key).blocks if block != blank)
        if size:
            result.append(PoolUse(name, size, 0))
    if size := extra_bytes(session):
        result.append(PoolUse("New steps, weather and changes of the screen", size, 0))
    result += [PoolUse(name, taken, 0) for name, taken, _ in room_taken(session) if taken]
    more = 0
    for key, table in session.schema.tables.items():
        if table.more and not table.more.apart:
            entries = session.entries(key)
            new = map(entries.__getitem__, range(len(entries) - table.more.count, len(entries)))
            more += sum(len(data) for data in new if data != table.more.blank)
    return [*result, PoolUse("New monsters", more, 0)] if more else result


def room_for(session: Session, key: str, index: int = 0) -> PoolUse:
    """The room where an entry of a table is stored."""
    pool = pool_of(session.expanded, key, index)
    if pool is None:
        raise DataError(f"{session.table(key).name} cannot change size")
    return pool_use(session, pool)


def fits(session: Session, expanded: bool | None = None) -> bool:
    return all(use.free >= 0 for use in space_report(session, expanded))


def _start(session: Session, pool: Pool) -> int:
    return session.table(pool.parts[0].table).offset if pool.start is None else pool.start


def _entries(session: Session, part: Part, expanded: bool | None = None) -> Entries:
    entries = _stored(session, session.table(part.table), expanded)
    if part.pointers:
        # Where these point does not exist any more, so they get an empty entry.
        for index, _ in entries.outside:
            entries = entries.separated(index).with_data(index, bytes([_FILLER]))
    if part.count is None or (part.first, part.count) == (0, len(entries)):
        return without_gaps(session.table(part.table), entries)
    return part_of(entries, part.first, part.count)


def _stored(session: Session, table: Table, expanded: bool | None = None) -> Entries:
    """The entries of a table that a ROM of this size has. None is the size that it has now."""
    entries, more = session.entries(table.key), table.more
    if more is None:
        return entries
    first = len(entries) - more.count
    if more.apart or not (session.expanded if expanded is None else expanded):
        return part_of(entries, 0, first)
    if more.filler is not None:
        for index in range(first, len(entries)):
            if entries[index] == more.blank:
                entries = entries.with_data(index, more.filler)
    return entries


def _with_more(session: Session, table: Table) -> Table:
    if table.more is None or table.more.apart or not session.expanded:
        return table
    most = None if table.most is None else table.most + table.more.count
    return replace(table, count=table.count + table.more.count, most=most, more=None)


def _table(session: Session, part: Part) -> Table:
    """The table as it is described where the part is stored."""
    table = _with_more(session, session.table(part.table))
    if part.pointers is None:
        return table
    return replace(table, pointers=part.pointers, count=part.pointers.count)


def build_rom(session: Session) -> bytes:
    writer = _Writer(session.rom.data)
    if session.expanded:
        _expand(session, writer)
        if has_own_graphics(session):
            _grow_more(session, writer)
    placed: list[tuple[Table, Entries]] = []
    changed = session.changed_tables()
    available = pools(session.expanded)
    for pool in available:
        if pool.start is not None or any(key in changed for key in pool.tables):
            placed += _write_pool(session, writer, pool)
    movable = {key for pool in available for key in pool.tables}
    for use in () if session.expanded else _only_expanded(session):
        raise ExportError(f"{use.name} need the expanded ROM")
    for key in changed:
        if key not in movable and session.table(key).blank is None:
            placed.append(_write_fixed(session, writer, session.table(key)))
    changes = (
        *sound_changes(session),
        *summon_changes(session),
        *member_changes(session),
        *values_of(session).changes(),
    )
    for offset, before, after, name in changes:
        if session.rom.data[offset : offset + len(before)] != before:
            raise ExportError(f"{name}: the ROM is not as expected at 0x{offset:X}")
        writer.write(offset, after, name)
    for index, data in enumerate(session.entries("monsterOwnGraphics")):
        if data:
            if len(data) != OWN_PICTURE:
                raise ExportError(f"The monster's own picture {index} has a wrong size")
            writer.write(picture_place(index).offset, data, f"Own picture {index}")
    for change in rule_changes(session):
        writer.write(change.offset, bytes((change.after,)), change.name)
    for table, _ in placed:
        _write_address(session, writer, table)
    result = writer.data
    result[CHECKSUM : CHECKSUM + 4] = checksum_bytes(result)
    _read_back(bytes(result), placed)
    return bytes(result)


def _expand(session: Session, writer: _Writer) -> None:
    """Double the ROM, make the game read the tables' new places, and blank the old ones."""
    writer.data += bytes([_FILLER]) * (EXPANDED_SIZE - len(writer.data))
    size = SIZE_3MB if has_own_graphics(session) else SIZE_2MB
    writer.write(SIZE_BYTE, bytes([size]), "ROM size")
    _patch(writer, "expansion", "Expansion code")
    ways_back = remembered_table(session) + bytes([_FILLER])
    if len(ways_back) > len(WAYS_BACK):
        raise ExportError("There are too many second entrances on the world maps")
    writer.write(WAYS_BACK.start, ways_back, "Second entrances")
    for pool in MOVED:
        for key in pool.tables:
            if pointers := session.table(key).pointers:
                writer.blank(pointers.offset, pointers.offset + pointers.length)
        writer.blank(_start(session, pool), pool.end)
    for table in map(session.table, MOVED_TABLES):
        writer.blank(table.offset, table.end)
    if cutscenes := cutscene_data(session):
        _patch(writer, "cutscenes", "The code for cutscenes")
    for offset, data in cutscenes:
        writer.write(offset, data, "Cutscenes")
    if extra_bytes(session):
        _patch(writer, "extras", "The code for new steps")
        for offset, data, name in extra_data(session):
            writer.write(offset, data, name)


def _grow_more(session: Session, writer: _Writer) -> None:
    """Add a third megabyte with the project's own graphics, and the code that reads it."""
    writer.data += bytes([_FILLER]) * (LARGE_SIZE - len(writer.data))
    _patch(writer, "graphics", "The code for new graphics")
    for offset, data, name in graphics_data(session):
        writer.write(offset, data, name)


def rom_size(session: Session) -> int:
    """How many megabytes the ROM will have."""
    return 1 if not session.expanded else 3 if has_own_graphics(session) else 2


def _patch(writer: _Writer, name: str, title: str) -> None:
    for change in load_patch(name):
        end = change.offset + len(change.before)
        if writer.data[change.offset : end] != change.before:
            raise ExportError(f"The code at 0x{change.offset:X} is not what it should be")
        writer.write(change.offset, change.after, title)


def _write_pool(session: Session, writer: _Writer, pool: Pool) -> list[tuple[Table, Entries]]:
    use = pool_use(session, pool)
    if use.free < 0:
        size = "expanded ROM" if session.expanded else "original ROM size"
        raise ExportError(f"{pool.name}: {-use.free:,} bytes too many for the {size}")
    placed = []
    start = at = _start(session, pool)
    body = bytearray()
    for part in pool.parts:
        table, entries = _table(session, part), _entries(session, part)
        data, pointers = join(table, entries, at)
        body += data
        if table.pointers:
            writer.write(table.pointers.offset, pointers, f"{table.name} pointers")
        placed.append((replace(table, offset=at, length=len(data)), entries))
        at += len(data)
    old_end = session.table(pool.tables[-1]).end if pool.start is None else pool.old_end
    body += bytes([_FILLER]) * max(0, (old_end or 0) - at)
    writer.write(start, bytes(body), pool.name)
    return placed


def _write_address(session: Session, writer: _Writer, table: Table) -> None:
    """Tell the program where a table is now, if it has the address in its code."""
    places, before = IN_CODE.get(table.key), session.table(table.key).offset
    if places is None or table.offset == before:
        return
    old, new = (to_cpu(at).to_bytes(3, "little") for at in (before, table.offset))
    for offsets, part in (
        (places.addresses, slice(0, 2)),
        (places.banks, slice(2, 3)),
        (places.both, slice(0, 3)),
    ):
        for offset in offsets:
            found = session.rom.data[offset : offset + len(old[part])]
            if found != old[part]:
                raise ExportError(f"{table.name}: the code at 0x{offset:X} is not as expected")
            if writer.data[offset : offset + len(found)] != new[part]:
                writer.write(offset, new[part], f"Address of {table.name}")


def _write_fixed(session: Session, writer: _Writer, table: Table) -> tuple[Table, Entries]:
    entries = _stored(session, table)
    data, pointers = join(table, entries)
    if len(data) > table.length:
        extra = len(data) - table.length
        raise ExportError(f"{table.name}: {extra} bytes too many")
    writer.write(table.offset, data + bytes([_FILLER]) * (table.length - len(data)), table.name)
    if pointers:
        writer.write(table.pointers.offset, pointers, f"{table.name} pointers")
    return replace(table, length=len(data)), entries


def _read_back(data: bytes, placed: list[tuple[Table, Entries]]) -> None:
    if not has_valid_checksum(data):
        raise ExportError("The exported ROM has a wrong checksum")
    for table, expected in placed:
        try:
            found = split(data, table)
            expected = without_gaps(table, expected)
        except DataError as error:
            raise ExportError(f"The exported ROM cannot be read back: {error}") from error
        for index in range(len(expected)):
            if found[index] != expected[index]:
                raise ExportError(f"{table.name} {index} is wrong in the exported ROM")


def find_entry(session: Session, rom: bytes, key: str, index: int) -> int:
    """Where an entry starts in a finished ROM."""
    pool = pool_of(session.expanded, key, index)
    for part in pool.parts if pool else ():
        table = _table(session, part)
        if part.table == key and part.first <= index < part.first + table.count:
            return read_pointers(rom, table.pointers)[index - part.first]
    return read_pointers(rom, session.table(key).pointers)[index]


def export_rom(session: Session, target: Path | str) -> None:
    _write(session, Path(target), build_rom(session))


def export_patch(session: Session, target: Path | str) -> None:
    built = build_rom(session)
    patch = create_patch(session.rom.data, built)
    if apply_patch(session.rom.data, patch) != built:
        raise ExportError("The patch does not produce the edited ROM")
    _write(session, Path(target), patch)


def _write(session: Session, target: Path, data: bytes) -> None:
    for protected in (session.rom.path, session.project.rom_path, session.project.path):
        if protected and is_same_file(target, protected):
            raise ExportError("Choose another file name. This one belongs to the project.")
    write_atomic(target, data)
