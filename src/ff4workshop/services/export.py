"""Building an edited ROM.

The build starts from the clean ROM, writes only the tables that changed, then reads them
back from the finished ROM and compares them with the project.
"""

from dataclasses import dataclass, replace
from pathlib import Path

from ff4workshop.errors import DataError, ExportError
from ff4workshop.model.entries import join, split
from ff4workshop.project.files import is_same_file, write_atomic
from ff4workshop.project.session import Session
from ff4workshop.rom.checksum import CHECKSUM, checksum_bytes, has_valid_checksum
from ff4workshop.rom.space import POOL_OF, POOLS, Pool
from ff4workshop.schema.tables import Table
from ff4workshop.services.bps import apply_patch, create_patch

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


def pool_use(session: Session, pool: Pool) -> PoolUse:
    start = session.table(pool.tables[0]).offset
    used = 0
    for key in pool.tables:
        entries = session.entries(key)
        used += len(entries.lead) + sum(map(len, entries.blocks))
    return PoolUse(pool.name, used, pool.end - start)


def space_report(session: Session) -> list[PoolUse]:
    return [pool_use(session, pool) for pool in POOLS]


def build_rom(session: Session) -> bytes:
    writer = _Writer(session.rom.data)
    placed: list[Table] = []
    changed = session.changed_tables()
    for pool in POOLS:
        if any(key in changed for key in pool.tables):
            placed += _write_pool(session, writer, pool)
    for key in changed:
        if key not in POOL_OF:
            placed.append(_write_fixed(session, writer, session.table(key)))
    result = writer.data
    result[CHECKSUM : CHECKSUM + 4] = checksum_bytes(result)
    _read_back(session, bytes(result), placed)
    return bytes(result)


def _write_pool(session: Session, writer: _Writer, pool: Pool) -> list[Table]:
    use = pool_use(session, pool)
    if use.free < 0:
        raise ExportError(f"{pool.name}: {-use.free} bytes too many for the original ROM size")
    placed = []
    start = at = session.table(pool.tables[0]).offset
    old_end = session.table(pool.tables[-1]).end
    body = bytearray()
    for key in pool.tables:
        table = session.table(key)
        data, pointers = join(table, session.entries(key), at)
        body += data
        writer.write(table.pointers.offset, pointers, f"{table.name} pointers")
        placed.append(replace(table, offset=at, length=len(data)))
        at += len(data)
    body += bytes([_FILLER]) * max(0, old_end - at)
    writer.write(start, bytes(body), pool.name)
    return placed


def _write_fixed(session: Session, writer: _Writer, table: Table) -> Table:
    data, pointers = join(table, session.entries(table.key))
    if len(data) > table.length:
        extra = len(data) - table.length
        raise ExportError(f"{table.name}: {extra} bytes too many")
    placed = replace(table, length=len(data))
    writer.write(table.offset, data + bytes([_FILLER]) * (table.length - len(data)), table.name)
    if pointers:
        writer.write(table.pointers.offset, pointers, f"{table.name} pointers")
    return placed


def _read_back(session: Session, data: bytes, placed: list[Table]) -> None:
    if not has_valid_checksum(data):
        raise ExportError("The exported ROM has a wrong checksum")
    for table in placed:
        expected = session.entries(table.key)
        try:
            found = split(data, table)
        except DataError as error:
            raise ExportError(f"The exported ROM cannot be read back: {error}") from error
        for index in range(len(expected)):
            if found[index] != expected[index]:
                raise ExportError(f"{table.name} {index} is wrong in the exported ROM")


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
