"""Named values packed into fixed records.

Writing a value changes only its own bits, so unknown bits always survive.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from ff4workshop.errors import DataError


@dataclass(frozen=True)
class Field:
    key: str
    name: str
    begin: int
    mask: int
    swapped: bool = False
    source: Any = None
    """The schema's description: labels, links, limits."""

    @property
    def shift(self) -> int:
        return (self.mask & -self.mask).bit_length() - 1

    @property
    def size(self) -> int:
        return (self.mask.bit_length() + 7) // 8

    @property
    def highest(self) -> int:
        return self.mask >> self.shift

    @property
    def _order(self) -> str:
        return "big" if self.swapped else "little"

    def read(self, data: bytes) -> int:
        return (self._raw(data) & self.mask) >> self.shift

    def write(self, data: bytes, value: int) -> bytes:
        if not 0 <= value <= self.highest:
            raise DataError(f"{self.name} must be from 0 to {self.highest}")
        raw = self._raw(data) & ~self.mask | value << self.shift
        end = self.begin + self.size
        return data[: self.begin] + raw.to_bytes(self.size, self._order) + data[end:]

    def _raw(self, data: bytes) -> int:
        if self.begin + self.size > len(data):
            raise DataError(f"{self.name} is outside the record")
        return int.from_bytes(data[self.begin : self.begin + self.size], self._order)


def fields(layout: dict[str, Any]) -> dict[str, Field]:
    """Return the numeric fields stored in a record layout."""
    result = {}
    for key, source in _properties(layout):
        if "external" in source:
            continue
        result[key] = Field(
            key=key,
            name=source.get("name", key),
            begin=source.get("begin", 0),
            mask=source.get("mask") or 0xFF,
            swapped=source.get("format") == "byteSwapped",
            source=source,
        )
    return result


def _properties(layout: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    if layout["type"] == "property":
        yield "value", layout
    elif layout["type"] == "assembly":
        for key, source in layout.get("assembly", {}).items():
            if isinstance(source, dict) and source.get("type") == "property" and "begin" in source:
                yield key, source
            elif isinstance(source, dict) and source.get("type") == "property":
                # The schema leaves out "begin" for the first byte, and for values
                # that are worked out rather than stored. Only the first kind has data.
                if key != "npcMSB":
                    yield key, source
