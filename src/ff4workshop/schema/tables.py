"""Where each table is in the ROM, and how its entries are laid out."""

import json
from dataclasses import dataclass, field, replace
from functools import cache
from importlib import resources
from typing import Any

from ff4workshop.rom.graphics import (
    BACKDROP_COLOURS,
    FIRST_SPRITE,
    NUMBERS,
    OWN_BACKDROPS,
    OWN_EFFECT_COLOURS,
    OWN_MAGIC,
    OWN_PALETTES,
    OWN_SPRITES,
    OWN_TILESETS,
    OWN_WEAPONS,
)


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
class More:
    count: int
    blank: bytes = b""
    """What such an entry holds as long as nothing uses it."""
    filler: bytes | None = None
    """What to write for it, if not the same."""
    apart: bool = False
    """True if they are stored somewhere else, in the 3 MB ROM. See services/own_graphics.py."""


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
    most: int | None = None
    """How many entries the game could find, if more can follow the ones in the ROM."""
    sequential: bool = False
    pointers: Pointers | None = None
    outside: bool = False
    """True if some pointers deliberately refer to data outside the table."""
    alias_of: str | None = None
    blank: bytes | None = None
    """What an entry holds at first in a table that the original ROM does not have."""
    more: "More | None" = None
    """Entries after those in the ROM, for which only the expanded ROM has room."""
    layout: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)
    labels: Any = field(default=None, hash=False, compare=False)

    @property
    def end(self) -> int:
        return (self.offset or 0) + self.length

    @property
    def in_rom(self) -> bool:
        """False for lists of names and views that have no storage of their own."""
        return self.offset is not None

    @property
    def is_note(self) -> bool:
        """True for what the project remembers but the game does not need."""
        return self.layout.get("type") == "note"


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
        most=source.get("most"),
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


_NAME = {"type": "note"}
_ADDED = (
    Table("moreEvents", "More Event Scripts", "array", None, 0, 256, blank=b"\xff",
          layout={"type": "script"}),
    Table("moreAnimationScripts", "More Animation Scripts", "array", None, 0, 49,
          blank=b"\x00\x00\xff", layout={"type": "data"}),
    Table("moreAnimationFrames", "More Animation Frames", "array", None, 0, 663, blank=b"\xff",
          layout={"type": "data"}),
    Table("itemRules", "Item Rules", "array", None, 0, 32, blank=b"", layout={"type": "data"}),
    Table("summonItems", "What Items Teach", "array", None, 0, 4, blank=b"",
          layout={"type": "data"}),
    Table("monsterOwnGraphics", "Own Pictures Of Monsters", "array", None, 0, 36, blank=b"",
          layout={"type": "data"}),
    Table("eventNames", "Your names of events", "array", None, 0, 512, blank=b"", layout=_NAME),
    Table("switchNames", "Your names of switches", "array", None, 0, 256, blank=b"", layout=_NAME),
    Table("monsterLists", "Your choice of monsters' attack lists", "array", None, 0, 255,
          blank=b"", layout=_NAME),
    Table("counterNames", "Your names of counters", "array", None, 0, 64, blank=b"", layout=_NAME),
    Table("mapExtras", "Weather Of Maps", "array", None, 0, 384, blank=b"\x00",
          layout={"type": "data"}),
    Table("npcNames", "Your names of characters", "array", None, 0, 512, blank=b"", layout=_NAME),
    Table("moreSamples", "More Instruments", "array", None, 0, 41, blank=b"\x09\x00\x01" + bytes(8),
          layout={"type": "data"}),
    Table("moreSampleSettings", "Settings Of More Instruments", "array", None, 0, 41,
          blank=bytes(5), layout={"type": "data"}),
    Table("fixedSongs", "Where Music Plays", "array", None, 0, 16, blank=b"",
          layout={"type": "data"}),
    Table("songNames", "Your names of songs", "array", None, 0, 70, blank=b"", layout=_NAME),
    Table("soundNames", "Your names of sounds", "array", None, 0, 128, blank=b"", layout=_NAME),
    Table("sampleNames", "Your names of instruments", "array", None, 0, 64, blank=b"",
          layout=_NAME),
    Table("cutscenes", "Cutscenes", "array", None, 0, 255, blank=b"", layout={"type": "data"}),
    Table("cutsceneSettings", "Settings Of Cutscenes", "array", None, 0, 128, blank=b"",
          layout={"type": "data"}),
    Table("cutsceneNames", "Your names of cutscenes", "array", None, 0, 255, blank=b"",
          layout=_NAME),
    Table("tilesetKinds", "Own Tilesets", "array", None, 0, OWN_TILESETS, blank=b"",
          layout={"type": "data"}),
    Table("tilesetPieces", "Graphics Of Own Tilesets", "array", None, 0, OWN_TILESETS, blank=b"",
          layout={"type": "data"}),
    Table("tilesetMoving", "Animated Tiles Of Own Tilesets", "array", None, 0, OWN_TILESETS,
          blank=b"", layout={"type": "data"}),
    Table("tilesetNames", "Your names of tilesets", "array", None, 0, OWN_TILESETS, blank=b"",
          layout=_NAME),
    Table("paletteKinds", "Own Colours Of Maps", "array", None, 0, OWN_PALETTES, blank=b"",
          layout={"type": "data"}),
    Table("paletteNames", "Your names of colours", "array", None, 0, OWN_PALETTES, blank=b"",
          layout=_NAME),
    Table("spriteKinds", "Own Sprites Of Characters", "array", None, 0, OWN_SPRITES, blank=b"",
          layout={"type": "data"}),
    Table("spriteNames", "Your names of sprites", "array", None, 0, OWN_SPRITES, blank=b"",
          layout=_NAME),
    Table("backdropKinds", "Own Battle Backgrounds", "array", None, 0, OWN_BACKDROPS, blank=b"",
          layout={"type": "data"}),
    Table("backdropNames", "Your names of battle backgrounds", "array", None, 0, OWN_BACKDROPS,
          blank=b"", layout=_NAME),
    Table("weaponPictureKinds", "Own Pictures Of Weapons", "array", None, 0, OWN_WEAPONS,
          blank=b"", layout={"type": "data"}),
    Table("weaponPictureNames", "Your names of weapon pictures", "array", None, 0, OWN_WEAPONS,
          blank=b"", layout=_NAME),
    Table("weaponPictures", "Graphics Of Own Weapon Pictures", "array", None, 0, OWN_WEAPONS,
          blank=b"", layout={"type": "data"}),
    Table("magicPictureKinds", "Own Pictures Of Magic", "array", None, 0, OWN_MAGIC, blank=b"",
          layout={"type": "data"}),
    Table("magicPictureNames", "Your names of magic pictures", "array", None, 0, OWN_MAGIC,
          blank=b"", layout=_NAME),
    Table("magicPictures", "Graphics Of Own Magic Pictures", "array", None, 0, OWN_MAGIC,
          blank=b"", layout={"type": "data"}),
    Table("effectColourKinds", "Own Colours Of Weapons And Magic", "array", None, 0,
          OWN_EFFECT_COLOURS, blank=b"", layout={"type": "data"}),
    Table("effectColourNames", "Your names of colours of weapons and magic", "array", None, 0,
          OWN_EFFECT_COLOURS, blank=b"", layout=_NAME),
    Table("mapBackdrops", "Own Battle Backgrounds Of Maps", "array", None, 0, 384, blank=b"\x00",
          layout={"type": "data"}),
)  # fmt: skip
"""Events 256 and up, animation scripts 79 and up and their pictures 361 and up, which need the
2 MB ROM, numbers that are in the program's code (see services/data/item_rules.py), notes that
stay in the project, instruments 23 and up with their settings, and music that is in the code (see
services/sound/), pictures that belong to one monster (see services/data/looks.py), cutscenes
(see services/cutscenes/), tilesets, colours and sprites of maps and battle backgrounds
(see services/own_graphics.py), and pictures and colours of weapons and magic (see
services/own_effects.py)."""

NEW_MONSTERS = 31
"""The game has 224 monsters, and 255 stands for none."""
_MORE = {
    "monsterProperties": More(NEW_MONSTERS, filler=bytes(10)),
    "monsterName": More(NEW_MONSTERS, b"\xff" * 8),
    "monsterGP": More(NEW_MONSTERS, bytes(2)),
    "monsterExperience": More(NEW_MONSTERS, bytes(2)),
    # The code in patches/expansion.asm lets new monsters count from the first of these.
    "monsterItems": More(64, bytes(4)),
    "monsterAgility": More(64, bytes(2)),
    "monsterScript": More(255),
    "monsterAction": More(255),
    "monsterActionMoon": More(255),
    # Up to the last number for a tileset. Those before the first own one stay empty.
    "mapTilesets": More(NUMBERS - 16, apart=True),
    "mapTileProperties": More(NUMBERS - 16, apart=True),
    "mapPalettes": More(OWN_PALETTES, apart=True),
    "mapSpriteGraphics": More(FIRST_SPRITE - 107 + OWN_SPRITES, apart=True),
    "battleBackgroundProperties": More(OWN_BACKDROPS, apart=True),
    "battleBackgroundGraphics": More(OWN_BACKDROPS, apart=True),
    "battleBackgroundOtherPalettes": More(OWN_BACKDROPS, apart=True),
    "battleBackgroundPalette": More(BACKDROP_COLOURS - 23, apart=True),
    "attackPalette": More(OWN_EFFECT_COLOURS, apart=True),
}
"""New monsters have their own part of the lists that are nearly full."""


@cache
def load_schema() -> Schema:
    text = resources.files(__package__).joinpath("ff4_us.json").read_text(encoding="utf-8")
    source = json.loads(text)
    tables = {key: _table(key, value) for key, value in source["tables"].items()}
    tables |= {table.key: table for table in _ADDED}
    tables |= {key: replace(tables[key], more=more) for key, more in _MORE.items()}
    return Schema(_with_aliases(tables), source["characters"], source["text"], source["scripts"])
