"""Edited graphics and colours, loaded by the game's own code into the console's memory."""

import json
from importlib import resources

import pytest
from cpu import Cpu
from test_battles_game import BATTLE_MAIN, Battle
from test_data_game import check_of
from test_testing import MAIN_LOOP, boot

from ff4workshop.codecs.graphics import pack_palette, pack_tiles
from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    BACKDROP,
    BATTLER,
    LIGHTS,
    MONSTER_PICTURE,
    PORTRAIT,
    SCREEN_PICTURE,
    SPRITE_PICTURE,
    SUMMON_PICTURE,
    TILE_PICTURE,
    WORLD_PICTURE,
    DataRef,
)  # fmt: skip
from ff4workshop.project.session import Session
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.test_sheet import build
from ff4workshop.services.testing import Testing

SOUND = (0x048000, 0x048004, 0x13FF12)
_TEXT = resources.files("ff4workshop.data").joinpath("test_sheets.json").read_text("utf-8")
_CHECKS = {
    check["id"]: check["start"]
    for sheet in json.loads(_TEXT)["sheets"]
    for check in sheet["checks"]
    if check["id"].startswith(("m13/", "m18/")) and "edit" in check["start"]
}
LATER = (ATTACK_PICTURE, SUMMON_PICTURE, PORTRAIT)
"""Loaded when a spell is used, and in the menu."""


@pytest.fixture(scope="module")
def testing(rom) -> Testing:
    maps = Maps(Session.new(rom, "Test"))
    return Testing(maps, Events(maps))


def book_of(session, edits=()) -> PictureBook:
    maps = sample(session, edits)
    return PictureBook(maps, Catalog(maps.session, maps.labels))


def fight(rom: bytes) -> Cpu:
    """Run a battle, with its graphics, until it waits for the player."""
    cpu = Cpu(rom)
    for address in SOUND:
        cpu.hooks[address] = lambda cpu: cpu._rtl("-", 0)
    cpu.run(Battle._find(rom, BATTLE_MAIN), limit=30_000_000)
    return cpu


def pieces(book: PictureBook, ref: DataRef) -> set[bytes]:
    """The pieces of a picture, as they are in the memory for pictures."""
    drawing = book.drawing(book.pages[ref], 0)
    depth = 2 if ref.kind == SCREEN_PICTURE else 4
    found = {drawing.piece(cell.at) for cell in drawing.picture.cells if cell}
    return {pack_tiles(piece, depth) for piece in found if any(piece)}


def colours(book: PictureBook, ref: DataRef) -> bytes:
    page = book.pages[ref]
    size = min(page.row_size, 8)
    row = 1 if ref.kind == TILE_PICTURE else 0
    values = book.colour_values(page.colours[0])[row * page.row_size + 1 :]
    return pack_palette(values[: size - 1])


@pytest.mark.parametrize("name", _CHECKS)
def test_the_game_shows_the_edits(testing, name):
    start = _CHECKS[name]
    rom = build(testing, check_of(testing, name))
    cpu = fight(rom) if "battle" in start else boot(rom)
    if name == "m13/lights":
        # They have the colours of the map until their first step.
        for _ in range(16):
            cpu.step()
            cpu.run(MAIN_LOOP)
    video, palette = bytes(cpu.vram), bytes(cpu.colours)
    book, before = book_of(testing.session, start["edit"]), book_of(testing.session)
    refs = {DataRef(*edit[2:4]) for edit in start["edit"] if edit[0] == "picture"}
    assert refs
    for ref in refs:
        if ref.kind in LATER:
            # Until then, it is enough that the ROM has it.
            places = book.store.changed_places()
            assert all(rom[at] == book.store.image[at] for at in places)
        elif ref.kind == LIGHTS:
            table = ("towerBlueLight", "towerRedLight", "towerYellowLight")[ref.index]
            light = book.session.entries(table)[0]
            assert light != before.session.entries(table)[0]
            at = (17, 33, 65)[ref.index] * 2
            assert palette[at : at + 2] in {light[i : i + 2] for i in range(0, 16, 2)}
        elif ref.kind == WORLD_PICTURE:
            values = book.colour_values(book.pages[ref].colours[0])[1:15]
            assert palette[2:30] == pack_palette(values)
            assert (
                book.session.entries("worldTilesets") != before.session.entries("worldTilesets")
                or values != before.colour_values(before.pages[ref].colours[0])[1:15]
            )
        else:
            assert ref.kind in (
                TILE_PICTURE, SPRITE_PICTURE, BATTLER, MONSTER_PICTURE, BACKDROP, SCREEN_PICTURE,
            )  # fmt: skip
            missing = [piece for piece in pieces(book, ref) if piece not in video]
            assert not missing, (ref, len(missing), len(pieces(book, ref)))
            if ref.kind != SCREEN_PICTURE:
                assert colours(book, ref) in palette
                recoloured = colours(before, ref) != colours(book, ref)
                assert recoloured or pieces(before, ref) != pieces(book, ref)
                if recoloured and ref.kind != TILE_PICTURE:
                    assert colours(before, ref) not in palette
