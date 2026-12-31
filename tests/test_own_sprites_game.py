"""Own sprites of characters, in the game's own code."""

import pytest
from test_events_game import make_editor
from test_own_graphics_game import DOWN, TOWN, UP, room, the_check
from test_staging_game import NAMING, PIECES, RECORDS, begin, screens

from ff4workshop.codecs.graphics import pack_tiles, unpack_tiles
from ff4workshop.project.session import Session
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import SPRITE, OwnGraphics
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.sprites import own_colours, walk_kind

LOADED, RECORD = 0x400, 15
PEOPLE = 47, 48, 147, 50, 51, 52
"""Characters that are together in the south of Baron."""
START = 16, 27


@pytest.fixture
def maps(rom) -> Maps:
    maps = Maps(Session.new(rom, "Test"))
    maps.session.set_expanded(True)
    return maps


def in_video(cpu, who: int) -> bytes:
    """The 32 pieces that the game has loaded for a character."""
    return bytes(cpu.vram[PIECES + who * LOADED : PIECES + (who + 1) * LOADED])


def stored(session: Session, sprite: int) -> bytes:
    data = session.entries("mapSpriteGraphics")[sprite]
    return pack_tiles(unpack_tiles(data, 3), 4)


@pytest.mark.parametrize(
    "sprites",
    [(0, 9, 12, 14, 16, 17), (24, 30, 45, 46, 47, 48), (59, 69, 70, 81, 106, 101)],
)
def test_copies_look_the_same_in_the_game(maps, sprites):
    session = maps.session
    for who, sprite in zip(PEOPLE, sprites, strict=True):
        session.set_entry("npcGraphicsProperties", who, bytes([sprite]))
    before = room(maps, TOWN, START)
    own = OwnGraphics(session)
    for who, sprite in zip(PEOPLE, sprites, strict=True):
        assert (
            own.copy(SPRITE, sprite, "Mine", [who], TOWN)
            == maps.session.entries("npcGraphicsProperties")[who][0]
        )
    after = room(maps, TOWN, START)
    for _ in range(14):
        assert before.draw() == after.draw()
        for cpu in (before, after):
            cpu.next_screen(13)
    records = slice(RECORDS, RECORDS + 12 * RECORD)
    assert before.ram[records] == after.ram[records]


def test_the_last_ones_of_both_banks(maps):
    own = OwnGraphics(maps.session)
    numbers = [own.copy(SPRITE, 17 + i % 20, f"Mine {i}", []) for i in range(64)]
    for who, own_one in zip((47, 48, 147, 50), (0, 31, 32, 63), strict=True):
        maps.session.set_entry("npcGraphicsProperties", who, bytes([numbers[own_one]]))
    cpu = room(maps, TOWN, START)
    for i, npc in enumerate(maps.characters(TOWN)):
        if npc.sprite >= 128:
            assert in_video(cpu, i) == stored(maps.session, npc.sprite)


def characters_right(changed: Maps, cpu) -> None:
    session = changed.session
    for i, npc in enumerate(changed.characters(TOWN)):
        if npc.sprite < 128:
            continue
        assert in_video(cpu, i) == stored(session, npc.sprite)
        record = cpu.ram[RECORDS + i * RECORD : RECORDS + (i + 1) * RECORD]
        fixed = own_colours(session, npc.sprite)
        assert record[2] & 3 == walk_kind(session, npc.sprite)
        assert record[14] == (npc.palette + 4 if fixed is None else fixed)


def test_the_town_check(maps):
    changed, cpu = the_check(maps, "sprites/town", (TOWN, 20, 27))
    assert {npc.sprite for npc in changed.characters(TOWN)} >= {128, 129}
    characters_right(changed, cpu)
    cpu.walk(UP, lambda cpu: cpu.map != TOWN)
    cpu.walk(DOWN, lambda cpu: cpu.map == TOWN)
    characters_right(changed, cpu)


A_BUTTON = 0x80


def test_the_event_check(maps):
    changed, cpu = the_check(maps, "sprites/event")
    characters_right(changed, cpu)
    cpu.walk(UP, lambda cpu: cpu.ram[0x1707] == 26)
    who, record = 11, RECORDS + 11 * RECORD
    cecil, slime = (stored(changed.session, number) for number in (130, 128))
    assert in_video(cpu, who) == cecil
    seen = []
    for screen in range(1500):
        cpu.held = A_BUTTON if screen < 8 else 0
        cpu.next_screen()
        picture = in_video(cpu, who)
        now = ("C" if picture == cecil else "S" if picture == slime else "?",
               cpu.ram[record + 10], cpu.ram[record + 14])  # fmt: skip
        if now[0] != "?" and (not seen or seen[-1] != now):
            seen.append(now)
    assert seen == [
        *(("C", pose, 3) for pose in (5, 4, 6, 7, 2)), ("S", 2, 5), ("S", 3, 5), ("C", 2, 3),
    ]  # fmt: skip


@pytest.mark.parametrize("like", [9, 17, 47, 60, 80])
def test_an_event_gives_an_own_sprite(rom, like):
    """The same as with the original one, also after a menu."""
    screens_of = []
    for own in (False, True):
        editor = make_editor(rom)
        sprite = like
        editor.maps.session.set_expanded(True)
        if own:
            sprite = OwnGraphics(editor.maps.session).copy(SPRITE, like, "Mine", [])
        cpu = begin(editor, f"FC 09 00 {sprite:02X} 05 D9 E9 01 F2 C8 FF")
        cpu.hooks[NAMING] = lambda cpu: cpu._rtl("-", 0)
        for _ in screens(cpu):
            pass
        screens_of.append((cpu.draw(), cpu.ram[RECORDS + 2], cpu.ram[RECORDS + 14]))
    assert screens_of[0] == screens_of[1]


def test_the_samples_can_be_made(maps):
    changed = sample(maps.session, [["sprite", 17, "One", [47], True]])
    assert not any(changed.session.entries("mapSpriteGraphics")[128])
