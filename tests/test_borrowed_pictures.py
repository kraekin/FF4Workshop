"""The first form of MomBomb, which is drawn with the picture of the Bomb of its battle."""

import pytest
from test_pictures_game import fight

from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import MONSTER, MONSTER_PICTURE, DataRef
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.monster_pictures import MonsterPictures
from ff4workshop.services.picture_memory import LAYOUTS, STARTS, drawn_from
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.story import load_points
from ff4workshop.services.testing import Options, Testing

BOMB, GRAY_BOMB, MOMBOMB, NOBODY = 85, 86, 164, 0xFF
FIGHT = 225
_TILEMAP, _TILES = 0x6CFD, 0x4000


@pytest.fixture
def books(session) -> DataBooks:
    return DataBooks(Events(Maps(session)))


def test_the_memory_is_shared_without_overlaps():
    for layout, places in enumerate(LAYOUTS):
        both = zip(STARTS[layout], places, strict=True)
        areas = [set(range(at, at + size)) for at, (size, _) in both]
        assert len(set().union(*areas)) == sum(map(len, areas)) <= 512
        for kind, (_, half) in enumerate(places):
            assert drawn_from(layout, kind, bool(half)) == kind
        assert drawn_from(layout, len(places), False) is None
    assert drawn_from(3, 0, True) == 1 and drawn_from(9, 0, False) is None


def test_the_game_draws_the_same(session):
    """Put together the picture on the screen of the console, pixel by pixel."""
    maps, pictures = Maps(session), MonsterPictures(session)
    cpu = fight(Testing(maps, Events(maps)).battle(Options(load_points()[0]), FIGHT))
    picture, place = pictures.get(MOMBOMB), pictures.boss_place(pictures.looks(MOMBOMB).boss)
    tiles, seen = unpack_tiles(bytes(cpu.vram[_TILES : _TILES + 512 * 32]), 4), bytearray()
    row_colours = set()
    for y in range(picture.height):
        for x in range(0, picture.width, 8):
            at = _TILEMAP + (y // 8 + place.y) * 64 + (x // 8 + place.x + 2) * 2
            word = cpu.ram[at] | cpu.ram[at + 1] << 8
            assert word & 0xC000 == 0
            start = (word & 0x3FF) * 64 + y % 8 * 8
            seen += tiles[start : start + 8]
            row_colours.add(word >> 10 & 7)
    assert bytes(seen) == picture.pixels
    (row,) = row_colours
    colours = unpack_palette(bytes(cpu.colours[row * 32 : row * 32 + 16]))
    assert [to_rgb(colour) for colour in colours][1:] == list(picture.colours[1:8])


def test_only_mombomb_borrows(session):
    pictures = MonsterPictures(session)
    assert {i: pictures.lender(i) for i in range(224) if pictures.lender(i) is not None} == {
        MOMBOMB: BOMB
    }
    assert pictures.get(MOMBOMB).pixels == pictures.get(BOMB).pixels


def test_it_follows_the_bomb(books, session):
    before = books.fights.pictures.get(MOMBOMB)
    books.fights.looks.look_like(BOMB, 0)
    after = books.fights.pictures.get(MOMBOMB)
    assert after != before and after.colours == before.colours


def test_other_colours_keep_the_picture(books):
    pictures = books.fights.pictures
    before = pictures.get(MOMBOMB)
    books.fights.looks.set_palette(MOMBOMB, 9)
    after = pictures.get(MOMBOMB)
    assert after.pixels == before.pixels and after.colours != before.colours


def test_the_bomb_has_to_stay(books, session):
    battles = books.fights.battles
    for monsters in ([MOMBOMB, NOBODY, NOBODY], [MOMBOMB, 0, NOBODY], [BOMB, MOMBOMB, NOBODY]):
        counts = [int(monster != NOBODY) for monster in monsters]
        with pytest.raises(DataError, match="MomBomb is drawn with the picture of Bomb"):
            battles.set_monsters(FIGHT, monsters, counts)
    assert not session.changed_tables()
    # Either of the two bombs is enough, because they have the same picture.
    battles.set_monsters(FIGHT, [MOMBOMB, NOBODY, GRAY_BOMB], [1, 0, 1])
    battles.set_monsters(FIGHT, [MOMBOMB, BOMB, NOBODY], [1, 1, 0])
    battles.set_monsters(4, [MOMBOMB, BOMB, NOBODY], [1, 1, 0])
    battles.set_monsters(5, [MOMBOMB, GRAY_BOMB, NOBODY], [1, 1, 0])


def test_the_pages_say_so(books, session):
    note = books.sections(DataRef(MONSTER, MOMBOMB))[0].note
    assert "the picture of Bomb" in note
    assert "the picture of" not in books.sections(DataRef(MONSTER, BOMB))[0].note
    maps = Maps(session)
    book = PictureBook(maps, Catalog(session, maps.labels))
    mine, bomb = (book.pages[DataRef(MONSTER_PICTURE, i)] for i in (MOMBOMB, BOMB))
    assert mine.views[0].picture.cells == bomb.views[0].picture.cells
    # Its own pieces are those of the second form.
    own = {cell.at for cell in mine.views[1].picture.cells if cell}
    assert not own & {cell.at for cell in mine.views[0].picture.cells if cell}
