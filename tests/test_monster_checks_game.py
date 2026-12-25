"""The ready-made edits of the sheet for new enemies, in the game's own code."""

import pytest
from test_battles_game import Battle
from test_data_game import check_of
from test_pictures_game import book_of, colours, fight, pieces
from test_testing import MAIN_LOOP, boot

from ff4workshop.model.data_refs import MONSTER_PICTURE, DataRef
from ff4workshop.model.own_pictures import picture_place
from ff4workshop.project.session import Session
from ff4workshop.rom.space import OWN_PICTURE
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.monster_pictures import MonsterPictures
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.story import load_points
from ff4workshop.services.test_sheet import build
from ff4workshop.services.testing import Options, Testing


@pytest.fixture(scope="module")
def testing(rom) -> Testing:
    maps = Maps(Session.new(rom, "Test"))
    return Testing(maps, Events(maps))


def test_a_new_enemy(testing):
    battle = Battle(build(testing, check_of(testing, "m16/enemy")))
    assert bytes(battle.ram[0x29AD:0x29B0]) == bytes((224, 32, 255))
    assert [battle.hp(slot) for slot in battle.monsters][:2] == [50, 50]
    first = battle.monsters[0]
    assert [battle.turn(first)[1] for _ in range(2)] == [b"\xf1\x00\xe1", b"\x1d"]


def test_only_the_new_one_looks_different(testing):
    maps = sample(testing.session, check_of(testing, "m16/enemy").start["edit"])
    now, before = MonsterPictures(maps.session), MonsterPictures(testing.session)
    assert now.get(32) == before.get(32)
    new = now.get(224)
    assert new.pixels != before.get(32).pixels and new.colours != before.get(32).colours


def test_a_larger_picture(testing):
    battle = Battle(build(testing, check_of(testing, "m16/size")))
    assert len(battle.monsters) == 3


@pytest.mark.parametrize("name", ["inn", "summon", "world", "speed"])
def test_the_others_start(testing, name):
    cpu = boot(build(testing, check_of(testing, f"m16/{name}")))
    assert cpu.pb << 16 | cpu.pc == MAIN_LOOP


@pytest.mark.parametrize(("name", "monster"), [("enemy", 224), ("size", 0)])
def test_the_game_draws_own_pictures(testing, name, monster):
    check = check_of(testing, f"m16/{name}")
    cpu = fight(build(testing, check))
    book, ref = book_of(testing.session, check.start["edit"]), DataRef(MONSTER_PICTURE, monster)
    video = bytes(cpu.vram)
    assert pieces(book, ref) and all(piece in video for piece in pieces(book, ref))
    assert colours(book, ref) in bytes(cpu.colours)


def test_pictures_from_every_bank(testing):
    """The first three monsters of a battle have pictures in three different banks."""
    maps = sample(testing.session, [["expand"], ["fight", "monsters", 0, [[1, 1], [2, 1], [3, 1]]]])
    session = maps.session
    for monster, slot in ((1, 13), (2, 14), (3, 35)):
        tiles = MonsterPictures(session).tiles(monster).ljust(OWN_PICTURE, b"\0")
        place, record = picture_place(slot), session.entries("monsterGraphicsProperties")[monster]
        high = place.high | record[3] & 0x80
        session.set_entry("monsterOwnGraphics", slot, bytes(tiles))
        session.set_entry(
            "monsterGraphicsProperties", monster, bytes((*record[:2], place.low, high))
        )
    own = Testing(maps, Events(maps))
    video = bytes(fight(own.battle(Options(load_points()[0]), 0)).vram)
    book = PictureBook(maps, Catalog(session, maps.labels))
    for monster in (1, 2, 3):
        found = pieces(book, DataRef(MONSTER_PICTURE, monster))
        assert found and all(piece in video for piece in found)
