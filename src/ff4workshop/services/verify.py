"""Checking the table definitions against a ROM.

Every table must split and join back to the same bytes. Each entry is then decoded and
encoded with the codec for its type.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ff4workshop.codecs import graphics, tilemap
from ff4workshop.codecs import record as records
from ff4workshop.codecs.monster import pack_monster, unpack_monster
from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.codecs.text import TextCodec
from ff4workshop.errors import DataError
from ff4workshop.model.entries import join, split
from ff4workshop.schema.tables import Schema, Table

Trip = Callable[[bytes], bytes]


@dataclass
class TableReport:
    table: Table
    rebuilt: bool = False
    codec: str = "none"
    entries: int = 0
    exact: int = 0
    equivalent: int = 0
    """Entries stored differently that decode to the same thing."""
    problems: list[str] = field(default_factory=list)


def verify_table(schema: Schema, rom: bytes, table: Table) -> TableReport:
    report = TableReport(table)
    try:
        entries = split(rom, table)
        data, pointers = join(table, entries)
    except DataError as error:
        report.problems.append(str(error))
        return report
    report.rebuilt = data == rom[table.offset : table.end]
    if table.pointers:
        start = table.pointers.offset
        report.rebuilt &= pointers == rom[start : start + table.pointers.length]
    trip = _round_trip(schema, table)
    if trip is None:
        return report
    report.codec, decode, encode = trip
    for index, block in enumerate(entries.blocks):
        if not block:
            continue
        report.entries += 1
        try:
            value = decode(block)
            again = encode(value)
            if again == block:
                report.exact += 1
            elif decode(again) == value:
                report.equivalent += 1
            else:
                report.problems.append(f"block {index} changes when encoded")
        except DataError as error:
            report.problems.append(f"block {index}: {error}")
    return report


def verify_all(schema: Schema, rom: bytes) -> list[TableReport]:
    return [verify_table(schema, rom, table) for table in schema.tables.values() if table.in_rom]


def _round_trip(schema: Schema, table: Table) -> tuple[str, Any, Any] | None:
    layout = table.layout
    formats = layout.get("format", [])
    formats = formats if isinstance(formats, list) else [formats]
    first = formats[0] if formats else ""
    if table.key.startswith("worldLayout"):
        grouped = table.key == "worldLayout1"
        return (
            "world row",
            lambda data: tilemap.unpack_world_row(data, grouped),
            lambda tiles: tilemap.pack_world_row(tiles, grouped),
        )
    if table.key.startswith("mapLayouts"):
        # An empty layout is a stray byte, not a map.
        return (
            "map",
            lambda data: tilemap.unpack_field(data) if len(data) > 1 else data,
            lambda tiles: tilemap.pack(tiles) if len(tiles) > 1 else tiles,
        )
    if first == "ff4-monster":
        return "monster", unpack_monster, pack_monster
    if first in ("snes2bpp", "snes3bpp", "snes4bpp"):
        depth = int(first[4])
        return (
            first,
            lambda data: _whole_tiles(data, depth),
            lambda value: graphics.pack_tiles(value[0], depth) + value[1],
        )
    if first == "linear4bpp":
        return first, graphics.unpack_linear4, graphics.pack_linear4
    if first == "bgr555":
        return first, graphics.unpack_palette, graphics.pack_palette
    if layout["type"] == "text":
        codec = TextCodec(schema, layout["encoding"])
        size = table.item_length if codec.fixed else None
        return (
            "text",
            lambda data: (codec.decode(data), data[codec.length(data) :]),
            lambda value: codec.encode(value[0], size) + value[1],
        )
    if layout["type"] == "script" and isinstance(layout["encoding"], str):
        script = ScriptCodec(schema, layout["encoding"])
        return "script", script.decode, script.encode
    if table.key == "mapDialog":
        codec = TextCodec(schema, "dialog")
        return (
            "text list",
            lambda data: split_strings(codec, data),
            lambda texts: b"".join(codec.encode(text) for text in texts),
        )
    size = layout.get("itemLength")
    if layout["type"] == "array" and size and records.fields(layout["assembly"]):
        found = records.fields(layout["assembly"])
        ending = 1 if str(first).startswith("terminated") else 0
        return (
            "record list",
            lambda data: _read_records(found, data, size, ending),
            lambda value: _write_records(found, value),
        )
    found = records.fields(layout)
    if found:
        return (
            "record",
            lambda data: _read_records(found, data, len(data), 0),
            lambda value: _write_records(found, value),
        )
    return None


Values = list[dict[str, int]]


def _read_records(
    found: dict[str, records.Field], data: bytes, size: int, ending: int
) -> tuple[bytes, int, Values]:
    """Read every field. The data must be whole records, plus any end marker."""
    if (len(data) - ending) % size:
        raise DataError(f"{len(data)} bytes is not a whole number of {size}-byte records")
    values = [
        {key: item.read(data[at : at + size]) for key, item in found.items()}
        for at in range(0, len(data) - ending, size)
    ]
    return data, size, values


def _write_records(found: dict[str, records.Field], value: tuple[bytes, int, Values]) -> bytes:
    """Write the values over inverted bits, so a field that writes nothing is caught."""
    data, size, values = value
    result = bytearray(data)
    for index, record in enumerate(values):
        original = data[index * size : (index + 1) * size]
        changed = original
        for item in found.values():
            changed = item.write(changed, item.read(original) ^ item.highest)
        for key, item in found.items():
            changed = item.write(changed, record[key])
        result[index * size : (index + 1) * size] = changed
    return bytes(result)


def _whole_tiles(data: bytes, depth: int) -> tuple[bytes, bytes]:
    """Unpack the whole tiles, and keep any leftover bytes separately."""
    whole = len(data) - len(data) % graphics.tile_size(depth)
    return graphics.unpack_tiles(data[:whole], depth), data[whole:]


def split_strings(codec: TextCodec, data: bytes) -> list[str]:
    """Read strings stored one after another."""
    result = []
    at = 0
    while at < len(data):
        length = codec.length(data[at:])
        result.append(codec.decode(data[at : at + length]))
        at += length
    return result
