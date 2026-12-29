"""Called monsters in the graphics window, compared with the sprites that the game shows."""

import pytest

from ff4workshop.codecs.graphics import pack_palette, unpack_tiles
from ff4workshop.model.data_refs import SUMMON_PICTURE, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.animations.stage import Scene, Stage
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.parts import parts_of
from ff4workshop.services.testing import Testing

FIRST_CALLED, CALLED = 77, 17
CALL = 0xC4
"""It makes the party disappear, whose colours are at the same place."""
SHOWN, BLOCKS = 0xF320, 0x160
"""Whether there is a called monster, and where its sprites are in the list."""
_SIDE, _GRID, _EMPTY = 16, 16, 0xE0


@pytest.fixture(scope="module")
def scene(rom):
    session = Session.new(rom, "Test")
    maps = Maps(session)
    return Stage(Testing(maps, Events(maps))), PictureBook(maps, Catalog(session, maps.labels))


def block(cpu, first: int) -> list[bytes]:
    """16 by 16 pixels from the memory for pictures."""
    tiles = [
        unpack_tiles(bytes(cpu.vram[at * 32 : at * 32 + 32]), 4)
        for at in (first, first + 1, first + _GRID, first + _GRID + 1)
    ]
    return [
        tiles[y // 8 * 2][y % 8 * 8 :][:8] + tiles[y // 8 * 2 + 1][y % 8 * 8 :][:8]
        for y in range(_SIDE)
    ]


def on_screen(cpu) -> tuple[dict, int] | None:
    """The pixels of the called monster by their place, and its row of colours."""
    found, rows = {}, set()
    for i in range(BLOCKS, 0x200, 4):
        x, y, number, flags = cpu.ram[0x300 + i : 0x304 + i]
        if y >= _EMPTY:
            continue
        rows.add(flags >> 1 & 7)
        lines = block(cpu, number + (flags & 1) * 256)
        for down, line in enumerate(lines):
            for across, value in enumerate(line[::-1] if flags & 0x40 else line):
                if value:
                    found[x + across, y + down] = value
    return (in_corner(found), rows.pop()) if found and len(rows) == 1 else None


def drawn(book, page, part) -> dict:
    drawing = book.drawing(page, 0, part)
    width, height = drawing.picture.width, drawing.picture.height
    pixels = ((x, y, drawing.colour_at(x, y)) for y in range(height) for x in range(width))
    return in_corner({(x, y): value for x, y, value in pixels if value})


def in_corner(pixels: dict) -> dict:
    """The same from its own corner, because called monsters move."""
    left, top = min(x for x, _ in pixels), min(y for _, y in pixels)
    return {(x - left, y - top): value for (x, y), value in pixels.items()}


@pytest.mark.parametrize("index", range(CALLED))
def test_every_pose_is_what_the_game_shows(scene, index):
    stage, book = scene
    page = book.pages[DataRef(SUMMON_PICTURE, index)]
    parts = parts_of(page, 0)
    left = [drawn(book, page, part) for part in parts.parts] if parts else [drawn(book, page, None)]
    assert len(left) == page.poses and all(left)
    colours = pack_palette(book.colour_values(page.colours[0])[1:8])
    coloured = False
    for _ in stage.play(stage.build()[0], Scene.attack(FIRST_CALLED + index, casting=CALL)):
        cpu = stage._cpu
        if cpu.ram[SHOWN] != 1:
            continue
        got = on_screen(cpu)
        if got is None:
            continue
        at = 256 + got[1] * 32 + 2
        coloured |= bytes(cpu.colours[at : at + 14]) == colours
        if got[0] in left:
            left.remove(got[0])
        if not left and coloured:
            return
    pytest.fail(f"{page.name}: {len(left)} poses never shown, colours {coloured}")
