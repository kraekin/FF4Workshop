"""Own pictures of weapons and magic and their colours, in the game's own code."""

from random import Random

import pytest
from test_data_game import check_of

from ff4workshop.codecs.graphics import pack_tiles, unpack_tiles
from ff4workshop.model.data_refs import LOOK, SWING, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.animations.book import AnimationBook
from ff4workshop.services.animations.links import has_look
from ff4workshop.services.animations.screen import Shot
from ff4workshop.services.animations.stage import Scene, Stage
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.export import rom_size
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_effects import (
    EFFECT_COLOURS,
    LOOKS,
    MAGIC,
    PALETTE,
    SWINGS,
    WEAPON,
    OwnEffects,
)
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.test_sheet import build
from ff4workshop.services.testing import Testing
from ff4workshop.simulator.fast import FastCpu

PARTS = range(4)
BATTLE_LOOP, SOUND, LEGEND = 0x0385D9, (0x048000, 0x048004, 0x13FF12), 25
MAGIC_LOADED, RANDOM = 0x02FEE1, slice(0x1900, 0x1A00)
_CALLED = range(77, 94)


class Steady(FastCpu):
    """The place in the list of random numbers moves on while the game waits, so it depends on
    how fast something loads. Here all of them are the same."""

    def __init__(self, rom: bytes) -> None:
        super().__init__(rom)
        self.hooks[MAGIC_LOADED] = lambda cpu: cpu.ram.__setitem__(RANDOM, bytes(256))


class Show:
    def __init__(self, rom) -> None:
        self.session = session = Session.new(rom, "Test")
        session.set_expanded(True)
        maps = Maps(session)
        catalog = Catalog(session, maps.labels)
        self.book = AnimationBook(catalog, PictureBook(maps, catalog))
        self.stage = Stage(Testing(maps, Events(maps)), Steady)
        self.own = OwnEffects(session)

    def play(self, scene: Scene) -> list[tuple]:
        """Everything that is on the screen, each time that it changes."""
        rom, _ = self.stage.build()
        return [
            (visible(shot, bytes(self.stage._cpu.vram)), bytes(shot.sprites),
             bytes(self.stage._cpu.colours))
            for shot in self.stage.play(rom, scene)
        ]  # fmt: skip

    def swing(self, item: int) -> list[tuple]:
        return self.play(self.book.page(DataRef(SWING, item)).scenes[0][1])


@pytest.fixture
def show(rom) -> Show:
    return Show(rom)


def visible(shot: Shot, vram: bytes) -> list[bytes]:
    """The graphics of all sprites that can be seen."""
    found, place = [], shot.port(0x2101)
    for i in range(128):
        _, y, tile, look = shot.sprites[i * 4 : i * 4 + 4]
        if y < 0xE0:
            start = (place & 7) << 14 | tile << 5
            start += ((place >> 3 & 3) + 1 << 13) if look & 1 else 0
            large = shot.sprites[512 + i // 4] >> i % 4 * 2 & 2
            for piece in (0, 32, 512, 544) if large else (0,):
                found.append(vram[start + piece : start + piece + 32])
    return found


def one_of_each(session: Session, table: str, numbers) -> list[int]:
    """The first user of each picture."""
    records, found = session.entries(table), {}
    for number in numbers:
        found.setdefault(records[number][1], number)
    return list(found.values())


@pytest.mark.parametrize("part", PARTS)
def test_copies_of_weapons_look_the_same(show, part):
    session = show.session
    usual = [i for i in range(0x60) if session.entries(SWINGS)[i] != bytes(4)]
    for item in one_of_each(session, SWINGS, usual)[part::4]:
        before, ref = show.swing(item), DataRef(SWING, item)
        colours, picture = session.entries(SWINGS)[item][:2]
        for like in range(4):  # Not only the first place.
            new = show.own.copy(WEAPON, picture, str(like), [ref])
            show.own.copy(EFFECT_COLOURS, colours, str(like), [ref])
        assert session.entries(SWINGS)[item][1] == new >= 35
        after = show.swing(item)
        assert len(before) == len(after) and len(before) > 30, item
        assert before == after, item


@pytest.mark.parametrize("part", PARTS)
def test_copies_of_magic_look_the_same(show, part):
    session = show.session
    attacks = [i for i in range(1, 176) if has_look(session, i) and i not in _CALLED]
    for index in one_of_each(session, LOOKS, [i - 1 for i in attacks])[part::4]:
        attack, ref = index + 1, DataRef(LOOK, index + 1)
        scene = Scene.attack(attack)
        before = show.play(scene)
        colours, picture = session.entries(LOOKS)[index][:2]
        for like in range(4):
            new = show.own.copy(MAGIC, picture, str(like), [ref])
            show.own.copy(EFFECT_COLOURS, colours, str(like), [ref])
        assert session.entries(LOOKS)[index][1] == new >= 35
        after = show.play(scene)
        assert len(before) == len(after) and len(before) > 5, attack
        assert before == after, attack


def test_what_was_drawn_is_there(show):
    """Also at the last places, and both pictures of a weapon that is thrown."""
    session, own = show.session, show.own
    axe, fire = DataRef(SWING, 57), DataRef(LOOK, 29)
    for _ in range(64):
        own.copy(WEAPON, 7, "", [axe])
        own.copy(EFFECT_COLOURS, 12, "", [axe, fire])
    for _ in range(40):
        own.copy(MAGIC, 11, "", [fire])
    assert session.entries(SWINGS)[57][:2] == bytes([127, 95])
    assert session.entries(LOOKS)[28][:2] == bytes([127, 71])
    weapon, magic = Random(1).randbytes(192), Random(2).randbytes(3072)
    colours = bytes((i * 3) & 0x7F for i in range(16))
    session.set_entry("weaponPictures", 63, weapon)
    session.set_entry("magicPictures", 39, magic)
    session.set_entry(PALETTE, 127, colours)
    for data, least, scene in (
        (weapon, 8, show.book.page(axe).scenes[0][1]), (magic, 20, Scene.attack(29)),
    ):  # fmt: skip
        pieces = pack_tiles(unpack_tiles(data, 3), 4)
        drawn = {pieces[i * 32 : i * 32 + 32] for i in range(len(data) // 24)}
        screens = show.play(scene)
        seen = {piece for shown, _, _ in screens for piece in shown}
        assert len(seen & drawn) >= least
        assert any(colours[2:] in values for _, _, values in screens)


def test_the_original_looks_the_same_beside_own_ones(show):
    """The colours have moved, and the code is another one."""
    scenes = Scene.attack(29), Scene.attack(21), Scene.weapon(25), Scene.attack(84, casting=0xC4)
    before = [show.play(scene) for scene in scenes]
    show.own.copy(WEAPON, 7, "", [])
    assert [show.play(scene) for scene in scenes] == before


@pytest.mark.parametrize("name", ["effects/hammer", "effects/fire", "effects/yours"])
def test_the_checks_in_the_game(show, name):
    """The battle starts, Cecil has the sword, and Palom knows the spells."""
    testing = show.stage._testing
    check = check_of(testing, name)
    cpu = FastCpu(build(testing, check))
    for address in SOUND:
        cpu.hooks[address] = lambda cpu: cpu._rtl("-", 0)
    assert cpu.go(frozenset([BATTLE_LOOP]), 40_000_000)
    members = [bytes(cpu.ram[0x2000 + i * 0x80 :][:0x40]) for i in range(5)]
    assert any(LEGEND in member[0x33:0x36:2] for member in members)
    known = bytes(cpu.ram[0x1560 : 0x1560 + 24 * 13])
    lists = [known[i : i + 24] for i in range(0, len(known), 24)]
    assert any({29, 30} <= set(one) for one in lists)
    maps = sample(show.session, check.start.get("edit", []))
    assert (rom_size(maps.session) == 3) == (name != "effects/yours")


def test_the_hammer_and_the_green_fire(show):
    testing = show.stage._testing
    for name, scene, table in (
        ("effects/hammer", Scene.weapon(LEGEND), "weaponPictures"),
        ("effects/fire", Scene.attack(29), "magicPictures"),
    ):
        session = sample(show.session, check_of(testing, name).start["edit"]).session
        maps = Maps(session)
        stage = Stage(Testing(maps, Events(maps)), Steady)
        rom, _ = stage.build()
        pieces = pack_tiles(unpack_tiles(session.entries(table)[0], 3), 4)
        drawn = {pieces[i : i + 32] for i in range(0, len(pieces), 32)} - {bytes(32)}
        colours, seen = session.entries(PALETTE)[64][2:], 0
        for shot in stage.play(rom, scene):
            shown = {*visible(shot, bytes(stage._cpu.vram))} & drawn
            seen += bool(shown) and colours in bytes(stage._cpu.colours)
        assert seen > 10, name
