"""The preview of a weapon next to a real turn, which the battle's own code works out."""

from dataclasses import replace

import pytest

from ff4workshop.model.data_refs import LOOK, SWING, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.animations import fighters, stage
from ff4workshop.services.animations.book import AnimationBook
from ff4workshop.services.animations.screen import Camera
from ff4workshop.services.animations.soundtrack import heard_screen, sounds_of
from ff4workshop.services.animations.stage import Stage
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.testing import Testing

DO_ATTACK, END = 0x03AD67, 0x037FF0
"""A whole turn of the one in $D2, and a place that no code uses."""
CLAW, HARP, BOW, STAR, SPEAR = 1, 68, 77, 64, 35
IN_FRONT, STANDING = 0xC0, 4
"""Where the attacker steps to, and the legs of someone who stands."""


@pytest.fixture(scope="module")
def made(rom):
    maps = Maps(session := Session.new(rom, "Test"))
    catalog = Catalog(session, maps.labels)
    book = AnimationBook(catalog, PictureBook(maps, catalog))
    return session, book, Stage(Testing(maps, Events(maps)))


def real_turn(show: Stage, hands: tuple[int, int]) -> tuple[list[bytes], bytes, int]:
    """The sprites of every screen while the first of the party hits the first monster."""
    rom, _ = show.build()
    if show._cpu is None:
        assert show._start(rom, lambda: False)
    cpu = show._put_back(rom)
    ram = cpu.ram
    cpu.hooks.clear()
    for address in stage._SOUND:
        cpu.hooks[address] = stage._skip
    ram[0x32DB], ram[0x32DF], ram[0x2033], ram[0x2035] = *hands, *hands
    ram[0x32DC] = ram[0x32E0] = 50
    ram[0x2051:0x2055] = bytes((0, 0, 0x80, 0))
    ram[0xD2], told = 0, []

    def graphics(cpu) -> None:
        if cpu.a & 0xFF == 5:
            told.append((bytes(ram[0x33C2:0x33E2]), ram[0x34C7], ram[0x34C8]))

    cpu.hooks[0x028003] = graphics
    cpu.a = cpu.x = cpu.y = cpu.d = 0
    cpu.db, cpu.p = 0x7E, 0x20
    cpu.push((END & 0xFFFF) - 1, 2)
    cpu.pb, cpu.pc = DO_ATTACK >> 16, DO_ATTACK & 0xFFFF
    camera, sprites = Camera(), []
    while len(sprites) < 1500:
        for _ in range(20):
            if cpu.go(frozenset((stage._NEXT_SCREEN, END)), 100_000):
                if cpu.pc == END & 0xFFFF:
                    ((script, kind, hits),) = told
                    assert kind == stage._HIT
                    return sprites, script, hits
                if ram[0x1811]:
                    break
                cpu.step()
        sprites.append(bytes(camera.take(cpu, None).sprites))
        cpu.finish_screen()
        cpu.step()
    raise AssertionError("The turn does not end")


def poses(screens: list[bytes]) -> list[tuple[list, int]]:
    """What the first of the party looks like, where, and for how many screens.

    Only standing in front is left out. A real turn waits there for the number of the damage.
    """
    result = []
    for sprites in screens:
        parts = [sprites[at : at + 4] for at in range(0, 512, 4)]
        # Their own tiles, in their own colours.
        pose = [one for one in parts if one[2] < 0x40 and one[3] & 0x0F == 2 and one[1] < 0xE0]
        in_front = pose[0][0] == IN_FRONT
        if in_front and pose[4][2] == STANDING:
            continue
        if result and result[-1][0] == pose:
            result[-1][1] += 1
        else:
            result.append([pose, 1])
    # When two things end at almost the same time, a pose may be there for a single screen.
    return [one for one in result if one[1] > 1 or one[0][0][0] != IN_FRONT]


@pytest.mark.parametrize("item", [CLAW, HARP, BOW, STAR, SPEAR])
def test_a_weapon_looks_as_in_a_real_turn(made, monkeypatch, item):
    _, book, show = made
    ((_, scene),) = book.page(DataRef(SWING, item)).scenes
    sprites, script, hits = real_turn(show, scene.hands)
    assert script.startswith(bytes((0xF8, 2, 0xC0)))
    monkeypatch.setattr(stage, "_HITS", hits)
    rom, _ = show.build()
    # The same one of the party in both, whoever would do it in the preview.
    scene = replace(scene, who=None)
    monkeypatch.setattr(stage, "_first_ready", lambda ram: 0)
    shown = poses([bytes(shot.sprites) for shot in show.play(rom, scene)])
    real = poses(sprites)
    assert [pose for pose, _ in shown] == [pose for pose, _ in real] and len(shown) > 15
    for (_, here), (_, there) in zip(shown[:-1], real[:-1], strict=True):
        assert abs(here - there) <= 1


def test_who_does_it(made):
    session, book, _ = made
    for item, who in (
        (0, fighters.YANG), (CLAW, fighters.YANG), (HARP, fighters.EDWARD),
        (22, fighters.CECIL_DARK),
        (25, fighters.CECIL), (SPEAR, fighters.KAIN), (46, fighters.EDGE), (STAR, fighters.EDGE),
        (7, fighters.RYDIA), (15, fighters.ROSA), (73, fighters.CID),
    ):  # fmt: skip
        ((_, scene),) = book.page(DataRef(SWING, item)).scenes
        assert scene.who == who, item
        assert scene.hands[1] == (CLAW if item == CLAW else 0)
    assert book.page(DataRef(LOOK, 1)).scenes[0][1].who == fighters.ROSA
    assert book.page(DataRef(LOOK, 29)).scenes[0][1].who == fighters.RYDIA


def test_someone_who_is_not_there_takes_a_place(made):
    """With their own picture, colours and name, and only for this animation."""
    session, book, show = made
    rom, _ = show.build()
    first = next(iter(show.play(rom, book.page(DataRef(LOOK, 1)).scenes[0][1])))
    yang = list(show.play(rom, book.page(DataRef(SWING, CLAW)).scenes[0][1]))[0]
    again = next(iter(show.play(rom, book.page(DataRef(LOOK, 1)).scenes[0][1])))

    def picture(shot) -> bytes:
        return b"".join(shot.video[:1])

    wanted = session.entries("characterGraphics")[fighters.YANG]
    assert picture(yang) == wanted != picture(first)
    assert picture(again) == picture(first)


@pytest.mark.parametrize("item", [HARP, BOW, STAR])
def test_arrows_and_notes_hit_more_than_once(made, monkeypatch, item):
    _, book, show = made
    ((_, scene),) = book.page(DataRef(SWING, item)).scenes
    rom, _ = show.build()
    several = len(list(show.play(rom, scene)))
    monkeypatch.setattr(stage, "_HITS", 1)
    assert several > len(list(show.play(rom, scene))) + 20


def test_asura_helps_the_party(made):
    _, book, _ = made
    for attack in range(77, 94):
        ((_, scene),) = book.page(DataRef(LOOK, attack)).scenes
        assert scene.at_monsters == (attack not in (90, 91, 92)), attack


def test_the_sounds_come_with_their_screens(made):
    session, book, show = made
    rom, _ = show.build()
    shots = list(show.play(rom, book.page(DataRef(LOOK, 77)).scenes[0][1]))
    heard = [(at, sound) for at, shot in enumerate(shots) for sound in shot.sounds]
    for speed in (1.0, 0.5, 0.25):
        track = sounds_of(session, shots, 0, speed)
        assert [(cue.effect, cue.pan) for cue in track.cues] == [tuple(one) for _, one in heard]
        for cue, (at, _) in zip(track.cues, heard, strict=True):
            assert abs(heard_screen(cue.step, speed) - at) < 1
    later = heard[0][0] + 1
    assert len(sounds_of(session, shots, later, 1.0).cues) == sum(at >= later for at, _ in heard)
    assert sounds_of(session, shots, len(shots), 1.0) is None
