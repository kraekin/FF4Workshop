"""Blocks of tiles and rooms kept for later. They belong to a tileset, not to a project."""

import json
from dataclasses import dataclass, replace
from pathlib import Path

from ff4workshop.errors import DataError
from ff4workshop.project.files import write_atomic
from ff4workshop.services.painting import Pattern
from ff4workshop.services.room_styles import Border, check


@dataclass(frozen=True)
class Stamp:
    name: str
    graphics: int
    pattern: Pattern
    border: Border | None = None
    """Only for a room. The pattern is then its sample."""
    ready: bool = False
    """Whether it comes with the program."""


class StampLibrary:
    def __init__(self, path: Path) -> None:
        self._path = path

    def all(self) -> list[Stamp]:
        if not self._path.exists():
            return []
        try:
            return [_read(item) for item in json.loads(self._path.read_text("utf-8"))]
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            raise DataError(f"The stamps in {self._path} cannot be read: {error}") from error

    def for_tileset(self, *keys: int) -> list[Stamp]:
        """The stamps kept under any of these. See stamp_keys in own_graphics.py."""
        return [stamp for stamp in self.all() if stamp.graphics in keys]

    def add(
        self, name: str, graphics: int, pattern: Pattern, border: Border | None = None
    ) -> Stamp:
        stamps = self.all()
        stamp = Stamp(name.strip() or ("Room" if border else "Stamp"), graphics, pattern, border)
        self._write([*stamps, stamp])
        return stamp

    def remove(self, stamp: Stamp) -> None:
        stamps = self.all()
        if stamp in stamps:
            stamps.remove(stamp)
            self._write(stamps)

    def rename(self, stamp: Stamp, name: str) -> None:
        stamps = self.all()
        if stamp in stamps and name.strip():
            stamps[stamps.index(stamp)] = replace(stamp, name=name.strip())
            self._write(stamps)

    def _write(self, stamps: list[Stamp]) -> None:
        items = [
            {
                "name": stamp.name,
                "tileset": stamp.graphics,
                "size": [stamp.pattern.width, stamp.pattern.height],
                "layers": [[layer, tiles.hex()] for layer, tiles in stamp.pattern.layers],
                **({"border": stamp.border} if stamp.border else {}),
            }
            for stamp in stamps
        ]
        write_atomic(self._path, json.dumps(items, indent=1, ensure_ascii=False).encode("utf-8"))


def _read(item: dict) -> Stamp:
    layers = tuple((layer, bytes.fromhex(tiles)) for layer, tiles in item["layers"])
    width, height = item["size"]
    pattern = Pattern(width, height, layers)
    border = tuple(map(int, item["border"])) if "border" in item else None
    if border:
        check(pattern, border)
    return Stamp(item["name"], item["tileset"], pattern, border)
