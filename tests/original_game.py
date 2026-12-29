"""Plays the original cutscenes in the game's own code, and the editor's version of them."""

from collections import Counter

from cutscene_game import (
    PLAYER,
    STEP_DONE,
    TOWN,
    VARIABLES,
    WAIT,
    Screen,
    moments,
    on_screen,
    play,
)

from ff4workshop.codecs.cutscene import pack_cutscene
from ff4workshop.model.cutscene import ROOM
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.originals import original
from ff4workshop.services.event_editing import event_place
from ff4workshop.services.export import build_rom

PROGRAMS = 0x4195
"""Where the game has the addresses of its own cutscenes."""
_WAIT_SHORT = 0x8F1E
_LAST = STEP_DONE & 0xFFFF
_BRIGHT = bytes.fromhex("E902")
"""A step that waits until the map before it is bright."""
BEFORE = {
    20: "FEFB245364", 21: "FEFB245344", 34: "FEFB22E320", 37: "FEFB22E320", 38: "FEFB22E320",
    41: "FEFB96CA20", 44: "FEFB245344", 54: "FEFC361100", 58: "FEAD890920", 59: "FEFC631064",
}  # fmt: skip
"""The step of an event that goes to the right place first."""
_OWN_SPRITES = 64
"""On a map with rooms, the others belong to the characters."""


class Shot:
    """What the game has prepared for one screen."""

    def __init__(self, cpu: Screen, *, by_game: bool = False) -> None:
        ram = cpu.ram
        self.scroll = cpu.word(0x65A), cpu.word(0x65C)
        # Some of the game's own programs set the console directly.
        shown = cpu.io[0x2100] if by_game else ram[0x680]
        self.light = 0 if shown & 0x80 else shown & 15
        self.parts = _parts(ram)
        in_room = ram[VARIABLES + 0x16] == ROOM
        self.pieces = on_screen(ram, _OWN_SPRITES if in_room else 128)


def _parts(ram) -> list[tuple[int, int, int]]:
    """Where all pieces of 8 pixels are, and which one and in which direction each of them is."""
    found = []
    for i in range(128):
        x, y, tile, look = ram[0x300 + i * 4 : 0x304 + i * 4]
        bits = ram[0x500 + (i >> 2)] >> (i & 3) * 2
        x -= 256 * (bits & 1)
        if y == 0xF0:
            continue
        size = 2 if bits & 2 else 1
        for down in range(size):
            for right in range(size):
                at_x = x + 8 * (size - 1 - right if look & 0x40 else right)
                at_y = (y + 8 * (size - 1 - down if look & 0x80 else down)) & 0xFF
                if -8 < at_x < 256 and at_y < 216:
                    piece = (tile | (look & 1) << 8) + right + down * 16
                    found.append((at_x, at_y, piece | (look & 0xC0) << 8))
    # The game sometimes draws the same twice at the same place, which nobody can see.
    return sorted(set(found))


def _rom(rom, number: int, mine: bool) -> bytes:
    session = Session.new(rom, "Test")
    session.set_expanded(True)
    table, index = event_place(16)
    before = bytes.fromhex(BEFORE[number]) if number in BEFORE else TOWN
    with session.step("Test"):
        session.separate(table, index)
        event = before + _BRIGHT + bytes((0xFD, number, 0xFF))
        session.set_entry(table, index, event)
        if mine:
            session.set_entry("cutscenes", number, pack_cutscene(original(number)))
    return bytes(build_rom(session))


def by_the_game(rom, number: int) -> list[Shot]:
    data = _rom(rom, number, mine=False)
    at = PROGRAMS + number * 2
    cpu = play(data, int.from_bytes(data[at : at + 2], "little"))
    shots, last = [], None
    while True:
        cpu.step()
        assert cpu.go(frozenset([STEP_DONE, WAIT, _WAIT_SHORT]), 4_000_000), cpu.where()
        if cpu.where().endswith(f"{_LAST:04X}"):
            return shots
        if cpu.ram[0x67A] != last:
            last = cpu.ram[0x67A]
            shots.append(Shot(cpu, by_game=True))


def by_the_editor(rom, number: int) -> list[Shot]:
    cpu = play(_rom(rom, number, mine=True), PLAYER)
    return [Shot(cpu) for _ in moments(cpu)]


def unlike(game: Shot, mine: Shot, near: int) -> int:
    """How many parts are not at the same place, and how many there are too many.

    An animation can be at another picture, as its clock runs on from the map before.
    """
    left, missing = list(mine.parts), 0
    for x, y, _ in game.parts:
        same = [one for one in left if abs(one[0] - x) <= near and abs(one[1] - y) <= near]
        if same:
            left.remove(min(same, key=lambda one: abs(one[0] - x) + abs(one[1] - y)))
        else:
            missing += 1
    return missing + len(left)


def other_pictures(game: list[Shot], mine: list[Shot]) -> int:
    """How much more often a piece is seen in one of the two, over the whole cutscene."""
    first, second = (Counter(part[2] for shot in shots for part in shot.parts)
                     for shots in (game, mine))  # fmt: skip
    return sum(abs(first[look] - second[look]) for look in {*first, *second})


__all__ = ["Shot", "by_the_editor", "by_the_game", "other_pictures", "unlike"]
