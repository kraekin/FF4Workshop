"""Where the tables that can grow are stored, and how far each can grow.

A pool is one or more neighbouring tables followed by unused filler. Tables in a pool can
grow and push each other along. A table that is in no pool cannot change size.

There are two sets of pools. The original 1 MB ROM has almost no room. The expanded 2 MB
ROM gives every full table its own bank or two, which patches/expansion.asm must match.
"""

from dataclasses import dataclass

from ff4workshop.rom.address import BANK_SIZE
from ff4workshop.schema.tables import Pointers

ORIGINAL_SIZE = 0x100000
EXPANDED_SIZE = 0x200000
LARGE_SIZE = 0x300000
"""With new graphics in the third megabyte. See rom/graphics.py."""


@dataclass(frozen=True)
class Part:
    """A table, or a range of its entries that has moved on its own."""

    table: str
    first: int = 0
    count: int | None = None
    pointers: Pointers | None = None
    """New pointers. None means the table's own."""


@dataclass(frozen=True)
class Pool:
    name: str
    parts: tuple[Part, ...]
    end: int
    """The file offset where something else begins."""
    start: int | None = None
    """None means where the first table is in the original ROM."""
    old_end: int | None = None
    """If the pool is where other data was, the end of that data."""

    @property
    def tables(self) -> tuple[str, ...]:
        return tuple(part.table for part in self.parts)


def _original(name: str, tables: tuple[str, ...], end: int) -> Pool:
    return Pool(name, tuple(map(Part, tables)), end)


_STAY = (
    _original("Item descriptions", ("itemDescription",), 0x7B000),
    _original("Battle messages", ("battleMessage",), 0x7B400),
    _original("Status names", ("statusName",), 0x7B500),
    # Code follows at once, so it can only get shorter.
    _original("The prophecy", ("prophecyText",), 0x9EB04),
    _original("The credits", ("creditsText",), 0x9F900),
    # The game finds a list by counting the ends of the ones before it.
    _original("Spells learned at a level", ("spellListLearned",), 0x7C8C0),
    _original("Spells known from the start", ("spellListInitial",), 0x7CA00),
    # The end of a script is where the next one begins, so there is nothing after the last.
    _original("Automatic battles", ("autoBattleScript",), 0x9FE67),
)
"""These are not full, or need more than a new address. They never move."""

SONGS = "Songs"
SOUND_BASE = 0x24000
"""Everything about music is found by its distance from here."""
SONG_COUNT, SAMPLE_COUNT, MORE_SAMPLES = 70, 22, 41


def _far(offset: int, count: int) -> Pointers:
    return Pointers(offset, count, 3, SOUND_BASE, cpu=False)


_SONG_POINTERS = 0x44000 - 3 * SONG_COUNT
_SOUND = Pool(
    "Songs and instruments",
    (Part("brrSamples"), Part("songScripts", 0, SONG_COUNT, _far(_SONG_POINTERS, SONG_COUNT))),
    _SONG_POINTERS,
)
"""Their pointers were between the instruments and the songs. After a change they come last, so
that both can use all of the room. services/sound/placing.py tells the game where they are."""

POOLS = (
    _original("Map layouts", ("mapLayouts1", "mapLayouts2"), 0xCFE60),
    # The byte at 0xA961F is $80 rather than filler, so it is left alone.
    _original("Chests, doors and triggers", ("mapTriggers1", "mapTriggers2"), 0xA961F),
    _original("NPC placement", ("npcProperties",), 0x99700),
    _original("NPC scripts", ("npcScript",), 0x9A300),
    _original("Event scripts", ("eventScript",), 0x97000),
    _original("Event trigger scripts", ("triggerScript",), 0x97660),
    _original("Event dialogue", ("eventDialog1",), 0x88000),
    _original("Map dialogue", ("mapDialog",), 0x90000),
    _original("More event dialogue", ("eventDialog2",), 0x9D200),
    _original("Battle dialogue", ("battleDialog",), 0x78000),
    _original("Overworld map", ("worldLayout1",), 0xB4400),
    _original("Underground map", ("worldLayout2",), 0xB6180),
    # The data for the view through the telescope begins at 0xB6B80.
    _original("Moon map", ("worldLayout3",), 0xB6B80),
    _original("World map entrances", ("worldTriggers",), 0xD0000),
    # Map names of the Japanese game follow. Nothing uses them.
    _original("Map names", ("mapTitle",), 0xA9AEF),
    _original("Monsters", ("monsterProperties",), 0x736C0),
    _original("What monsters do and when", ("monsterScript", "monsterConditionScript"), 0x76700),
    _original("Monsters' attacks", ("monsterAction",), 0x77200),
    _original("Monsters' attacks on the moon", ("monsterActionMoon",), 0x73AC0),
    _original("Battle animations", ("attackAnimationScript",), 0x7DDE0),
    _original("Pictures of battle animations", ("attackAnimationFrame",), 0x80000),
    _SOUND,
    *_STAY,
)


def _part(table: str, bank: int, at: int, data: int, count: int, first: int = 0) -> Part:
    """Pointers at an address in a bank, counting from the start of the data."""
    start = bank * BANK_SIZE
    pointers = Pointers(start + at - 0x8000, count, 2, start + data - 0x8000, cpu=False)
    return Part(table, first, count, pointers)


def _moved(name: str, bank: int, data: int, *parts: Part, banks: int = 1) -> Pool:
    start = bank * BANK_SIZE
    return Pool(name, parts, start + banks * BANK_SIZE, start + data - 0x8000)


def _within(name: str, bank: int, first: int, last: int, part: Part) -> Pool:
    """A part of a bank."""
    start = bank * BANK_SIZE - 0x8000
    return Pool(name, (part,), start + last, start + first)


def _single(name: str, bank: int, table: str, count: int, data: int, first: int = 0) -> Pool:
    """One table with its pointers at the start of its own bank."""
    return _moved(name, bank, data, _part(table, bank, 0x8000, data, count, first))


_BATTLE = Part("battleDialog", 0, 186, Pointers(0x2A * BANK_SIZE, 186, 2, 0x2A0000, cpu=True))

_MORE_EVENTS = Part(
    "moreEvents", 0, 256, Pointers(0x24 * BANK_SIZE + 0x200, 256, 2, 0x360000, True)
)


def _animations(table: str, at: int, count: int) -> Part:
    return Part(table, 0, count, Pointers(0x39 * BANK_SIZE + at - 0x8000, count, 2, 0x390000, True))


def _layouts(name: str, group: int, table: str, first: int) -> Pool:
    """128 layouts in two banks. The pointers of all groups are together in the first."""
    pointers = Pointers(
        0x2C * BANK_SIZE + group * 0x100, 128, 2, (0x2C + group * 2) * BANK_SIZE, cpu=False
    )
    data = 0x8000 if group else 0x8300
    return _moved(name, 0x2C + group * 2, data, Part(table, first, 128, pointers), banks=2)


SAMPLE_POINTERS, SAMPLE_LOOPS, SAMPLE_TUNING = 0x1D0100, 0x1D0200, 0x1D0300
"""Where the expanded ROM has the settings of instruments. The first of each is for number 0."""

EXPANDED_POOLS = (
    _layouts("Map layouts 0 to 127", 0, "mapLayouts1", 0),
    _layouts("Map layouts 128 to 255", 1, "mapLayouts1", 128),
    _layouts("Map layouts, underground and moon", 2, "mapLayouts2", 0),
    _moved(
        "Chests, doors and triggers",
        0x21,
        0x8300,
        _part("mapTriggers1", 0x21, 0x8000, 0x8300, 256),
        _part("mapTriggers2", 0x21, 0x8200, 0x8300, 128),
    ),
    _single("NPC placement", 0x22, "npcProperties", 384, 0x8300),
    _single("NPC scripts", 0x23, "npcScript", 512, 0x8400),
    _single("Event scripts", 0x24, "eventScript", 256, 0x8400),
    _moved("Event scripts from 256 on", 0x36, 0x8000, _MORE_EVENTS),
    _single("Event trigger scripts", 0x37, "triggerScript", 256, 0x8200),
    _single("Event dialogue 0 to 255", 0x25, "eventDialog1", 256, 0x8200),
    _single("Event dialogue 256 to 511", 0x26, "eventDialog1", 256, 0x8200, first=256),
    _single("Map dialogue, overworld side", 0x28, "mapDialog", 256, 0x8200),
    _single("Map dialogue, underground and moon", 0x29, "mapDialog", 128, 0x8100, first=256),
    _single("More event dialogue", 0x27, "eventDialog2", 256, 0x8200),
    _moved("Battle dialogue", 0x2A, 0x8174, _BATTLE),
    _single("Overworld map", 0x32, "worldLayout1", 256, 0x8200),
    _single("Underground map", 0x33, "worldLayout2", 256, 0x8200),
    _single("Moon map", 0x34, "worldLayout3", 64, 0x8080),
    _single("World map entrances", 0x2B, "worldTriggers", 3, 0x8006),
    # The game finds a name by counting from the first one, so there are no pointers.
    _moved("Map names", 0x35, 0x8000, Part("mapTitle")),
    # In one bank, because the code has one bank number for both lists of attacks.
    # The conditions come first: at $8000 the code knows that new monsters share them.
    _moved(
        "What monsters do and when",
        0x38,
        0x8000,
        Part("monsterConditionScript"),
        Part("monsterScript"),
        Part("monsterAction"),
        Part("monsterActionMoon"),
    ),
    _within(
        "Monsters", 0x3E, 0x8200, 0xA000, _part("monsterProperties", 0x3E, 0x8000, 0x8000, 255)
    ),
    _within("Monster names", 0x3E, 0xA000, 0xA7F8, Part("monsterName")),
    _within("GP from monsters", 0x3E, 0xA800, 0xA9FE, Part("monsterGP")),
    _within("Experience from monsters", 0x3E, 0xAA00, 0xABFE, Part("monsterExperience")),
    _within("What monsters leave", 0x3E, 0xAC00, 0xAE00, Part("monsterItems")),
    _within("Speed of monsters", 0x3E, 0xAE00, 0xAF00, Part("monsterAgility")),
    # In one bank, although the code could have two. The number of a script times 2 has to fit
    # in a byte, and a script finds its pictures in 8 groups of 128.
    _moved(
        "Battle animations",
        0x39,
        0x8900,
        _animations("attackAnimationScript", 0x8000, 79),
        _animations("moreAnimationScripts", 0x8000 + 79 * 2, 49),
        _animations("attackAnimationFrame", 0x8100, 361),
        _animations("moreAnimationFrames", 0x8100 + 361 * 2, 663),
    ),
    _moved(
        SONGS, 0x3A, 0x8340, Part("songScripts", 0, SONG_COUNT, _far(0x1D0000, SONG_COUNT)), banks=4
    ),
    # These stay, and get the room that the songs leave.
    Pool(
        "Instruments",
        (
            Part("brrSamples", 0, SAMPLE_COUNT, _far(SAMPLE_POINTERS + 3, SAMPLE_COUNT)),
            Part(
                "moreSamples",
                0,
                MORE_SAMPLES,
                _far(SAMPLE_POINTERS + 3 + 3 * SAMPLE_COUNT, MORE_SAMPLES),
            ),
        ),
        0x44000,
        0x2498A,
        old_end=0x438B9,
    ),
    *_STAY,
)

MOVED = tuple(pool for pool in POOLS if pool not in (_SOUND, *_STAY))
"""The original pools that are empty once the ROM is expanded."""


MOVED_TABLES = ("monsterName", "monsterGP", "monsterExperience", "monsterItems", "monsterAgility")
"""Tables of a fixed size that also have a new place there."""

OWN_PICTURE = 72 * 32
"""The most that one monster's picture needs: 6 by 12 pieces with 15 colours."""


@dataclass(frozen=True)
class PictureBank:
    """Where monsters' own pictures are, as the records of the monsters have it."""

    number: int
    """Banks 0 to 4 are those of the original game."""
    bank: int
    first: int
    count: int


PICTURE_BANKS = (
    PictureBank(5, 0x18, 0x8000, 14),
    PictureBank(6, 0x19, 0x8000, 14),
    PictureBank(7, 0x3E, 0xB000, 8),
)
"""The first two are where the map layouts were."""


@dataclass(frozen=True)
class CodePlaces:
    """Where the program has the address of a table: only the address, the bank, or both."""

    addresses: tuple[int, ...]
    banks: tuple[int, ...]
    both: tuple[int, ...]


_ATTACK_BANKS = (0x192AD, 0x19406)
IN_CODE = {
    "monsterScript": CodePlaces((0x191AB, 0x19301), (0x191AE, 0x19304), (0x191BA, 0x19310)),
    "monsterConditionScript": CodePlaces(
        (0x191E4, 0x1933A), (0x191E7, 0x1933D), (0x191F3, 0x19349)
    ),
    "monsterAction": CodePlaces((0x192A2, 0x193FB), _ATTACK_BANKS, (0x192BA, 0x19413)),
    "monsterActionMoon": CodePlaces((0x192AA, 0x19403), _ATTACK_BANKS, (0x192CC, 0x19425)),
}
"""Tables without pointers, which the program finds by an address in its code. The first place
of each kind loads what a monster does when it is attacked, the second what it does in its turn.
(LoadAICounter and LoadAIScript in init.asm)"""

WAYS_BACK = range(0x101000, 0x102000)
"""The entrances to remember, after the code in bank $20. See services/ways_out.py."""

CUTSCENES = (
    range(0x102000, 0x107600),
    range(0x80400, 0x88000),
    range(0x88300, 0x90000),
    range(0x90200, 0x97000),
    range(0xB8300, 0xC0000),
    range(0xB0480, 0xB4400),
    range(0x9A700, 0x9D200),
    range(0x7E0B2, 0x80000),
    range(0xB4480, 0xB6180),
)
"""The cutscenes of the project. The first has a list of them. The others were dialogue, event
scripts, layouts of maps and pictures of animations, which the expanded ROM has elsewhere. Each is
within one bank. See services/cutscenes/compiling.py."""

TEST_BANK = 0x3F
"""Never used for tables, so that a test can put its saved game and code there."""


def pools(expanded: bool) -> tuple[Pool, ...]:
    return EXPANDED_POOLS if expanded else POOLS


def pool_of(expanded: bool, key: str, index: int = 0) -> Pool | None:
    """The pool that holds an entry of a table."""
    for pool in pools(expanded):
        for part in pool.parts:
            if part.table == key and (
                part.count is None or part.first <= index < part.first + part.count
            ):
                return pool
    return None
