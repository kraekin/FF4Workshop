"""Where each table is in the ROM, and how its entries are laid out."""

import json
from dataclasses import dataclass, field, replace
from functools import cache
from importlib import resources
from typing import Any


@dataclass(frozen=True)
class Pointers:
    offset: int
    count: int
    size: int
    base: int
    cpu: bool
    """True: a pointer plus base is a CPU address. False: it is a file offset."""

    @property
    def length(self) -> int:
        return self.count * self.size


@dataclass(frozen=True)
class Table:
    key: str
    name: str
    kind: str
    offset: int | None
    length: int
    count: int
    item_length: int | None = None
    items: tuple[tuple[int, int], ...] = ()
    terminator: int | None = None
    sequential: bool = False
    pointers: Pointers | None = None
    outside: bool = False
    """True if some pointers deliberately refer to data outside the table."""
    alias_of: str | None = None
    layout: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)
    labels: Any = field(default=None, hash=False, compare=False)

    @property
    def end(self) -> int:
        return (self.offset or 0) + self.length

    @property
    def in_rom(self) -> bool:
        """False for lists of names and views that have no storage of their own."""
        return self.offset is not None


@dataclass(frozen=True)
class Schema:
    tables: dict[str, Table]
    characters: dict[str, dict[str, str]]
    text: dict[str, list[str]]
    scripts: dict[str, Any]


def _table(key: str, source: dict[str, Any]) -> Table:
    pointers = source.get("pointers")
    if pointers:
        numbers = {name: int(pointers[name], 0) for name in ("offset", "base")}
        pointers = Pointers(**(pointers | numbers))
    return Table(
        key=key,
        name=source["name"] or key,
        kind=source["kind"],
        offset=int(source["offset"], 0) if "offset" in source else None,
        length=source.get("length", 0),
        count=source.get("count", 1),
        item_length=source.get("item_length"),
        items=tuple(tuple(item) for item in source.get("items", ())),
        terminator=source.get("terminator"),
        sequential=source.get("sequential", False),
        pointers=pointers,
        outside=source.get("outside", False),
        layout=source["layout"],
        labels=source.get("labels"),
    )


def _with_aliases(tables: dict[str, Table]) -> dict[str, Table]:
    """Mark tables that are a second name for all or part of an earlier, larger one."""
    result: dict[str, Table] = {}
    stored = sorted(
        (table for table in tables.values() if table.in_rom), key=lambda t: (t.offset, -t.length)
    )
    owners: dict[str, str] = {}
    current: Table | None = None
    for table in stored:
        if current and table.end <= current.end:
            owners[table.key] = current.key
        else:
            current = table
    for key, table in tables.items():
        result[key] = replace(table, alias_of=owners[key]) if key in owners else table
    return result


@cache
def load_schema() -> Schema:
    text = resources.files(__package__).joinpath("ff4_us.json").read_text(encoding="utf-8")
    source = json.loads(text)
    tables = {key: _table(key, value) for key, value in source["tables"].items()}
    return Schema(_with_aliases(tables), source["characters"], source["text"], source["scripts"])
