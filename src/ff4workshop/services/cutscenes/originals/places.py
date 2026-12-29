"""The original cutscenes with earthquakes, and those on maps with rooms."""

from ff4workshop.model.cutscene import (
    BLUE,
    GREEN,
    KNOT,
    SPIRAL,
    Angle,
    CameraKey,
    Cutscene,
    Effect,
    End,
    Kind,
    Start,
    Turn,
)
from ff4workshop.services.cutscenes.originals.parts import (
    BOMB,
    BOOM,
    CENTRE,
    GROUND_BLAST,
    HIGH,
    MIST,
    PARTY,
    SPARKLE,
    UNDERGROUND,
    blast_place,
    blasts,
    fade_in,
    fade_out,
    here,
    room,
    sounds,
    still,
    tile,
)
from ff4workshop.services.cutscenes.rows import MAP_COLOURS

_TITAN = 0xEC
_PARTY_COLOURS = 2
"""Colours of the characters of the party, which the mist has as well."""
_VILLAGE, _MIST_CAVE, _FABUL, _CANNON, _CPU, _TOWER = 1, 108, 38, 293, 189, 173
_TOWER_EDGE = 172
_FIRE_SOUND = 0x51


def _earthquake(
    x: int, y: int, down: int, sound: int, *more: Effect, battle: int | None = None
) -> Cutscene:
    fire = blast_place(0x70, 0x70, 2, down)
    return Cutscene(
        640,
        (CameraKey(0, *tile(x, y), HIGH),),
        effects=(
            fade_in(0, 64), Effect(Kind.SHAKE, 128, 512), *sounds(sound, 128), *more,
            blasts(128, 512, 8, fire, look=GROUND_BLAST), fade_out(512, 124),
        ),
        start=Start.CUT, end=End.BLACK, map_song=False, battle=battle,
    )  # fmt: skip


def titans_earthquake() -> Cutscene:
    """4: Rydia calls Titan, and mountains rise."""
    quiet = Effect(Kind.FADE_SONG, 0), Effect(Kind.FADE_SONG, 520)
    return _earthquake(99, 119, 3, 0x42, *quiet, battle=_TITAN)


def the_way_below() -> Cutscene:
    """14: the way to the underground opens."""
    return _earthquake(105, 211, 2, 0x5E)


def cannon_at_the_tanks() -> Cutscene:
    """54: the Super Cannon destroys the tanks, and the party sees it."""
    return here(
        192, (54, 17), (still(PARTY, CENTRE, CENTRE, Turn.DOWN),),
        (Effect(Kind.SHAKE, 0, 192), *sounds(BOOM, 0),
         blasts(0, 223, 4, (774, 310, 2, 2), (774, 214, 2, 2), on_map=True)),
        zoom=0, world=UNDERGROUND, vehicles=True,
    )  # fmt: skip


def from_above() -> Cutscene:
    """51: Sight, or a dwarven bread, shows the world until somebody presses a button."""
    far, way = 32, 88
    x, y = tile(102, 158)
    return here(
        2 * way + 2, (102, 158), (),
        (Effect(Kind.VOLUME, 0, 0, (0,)), Effect(Kind.BUTTON, way),
         Effect(Kind.VOLUME, way + 1, 0, (1,))),
        camera=(CameraKey(0, x, y), CameraKey(way, x, y, far),
                CameraKey(way + 1, x, y, far), CameraKey(2 * way + 1, x, y)),
        angle=Angle.ABOVE,
    )  # fmt: skip


def _circle(
    kind: int, count: int, first: int, last: int, turn: int, *,
    start: int = 0, length: int, style: int = SPIRAL, colours: int = MAP_COLOURS[0],
) -> Effect:  # fmt: skip
    values = (style, 112, 112, kind, colours, count, first, last, turn)
    return Effect(Kind.LIGHTS, start, length, values)


def bomb_ring() -> Cutscene:
    """2: the bombs leave the ring."""
    return room(380, _VILLAGE, (8, 16), _circle(BOMB, 8, 0, 190, 2, length=380))


def the_village_burns() -> Cutscene:
    """8: they fly around, and everything gets red."""
    return room(
        576, _VILLAGE, (8, 16),
        _circle(BOMB, 16, 192, 48, 0, length=288, style=KNOT),
        _circle(BOMB, 16, 48, 192, 32, start=288, length=288, style=KNOT),
        Effect(Kind.TINT, 0, 576, (BLUE | GREEN, 16, 31, 32)),
        *sounds(_FIRE_SOUND, 0), *sounds(0, 575),
    )  # fmt: skip


def healing() -> Cutscene:
    """6: sparkles come together."""
    return room(189, _TOWER_EDGE, (14, 16), _circle(SPARKLE, 16, 190, 1, 2, length=189))


def the_mist_gathers() -> Cutscene:
    """7: the mist becomes a dragon."""
    mist = _circle(MIST, 16, 190, 1, 2, length=189, colours=_PARTY_COLOURS)
    return room(189, _MIST_CAVE, (27, 4), mist)


_CASTLE_HITS = (
    (0x40, 0x40), (0xA0, 0xA0), (0x30, 0x80), (0x80, 0x20),
    (0xC0, 0xB0), (0x20, 0x20), (0xA0, 0x80), (0x80, 0x30),
)  # fmt: skip


def the_castle_is_hit() -> Cutscene:
    """12: airships and tanks fight, seen from inside of a castle."""
    hits = [blasts(i * 64, 64, 8, blast_place(x, y, 2, 2)) for i, (x, y) in enumerate(_CASTLE_HITS)]
    return room(509, _FABUL, (16, 27), *hits, Effect(Kind.QUAKE, 0, 509, (0,)),
                *sounds(BOOM, *range(0, 509, 64)))  # fmt: skip


def _explodes(number: int, place: tuple[int, int], x: int, y: int, *more: Effect) -> Cutscene:
    """The game does the same in three places."""
    return room(382, number, place, blasts(0, 382, 8, blast_place(x, y, 2, 2)),
                Effect(Kind.QUAKE, 0, 382, (0,)), *sounds(BOOM, *range(45, 382, 64)),
                *more)  # fmt: skip


def the_cannon_explodes() -> Cutscene:
    """30: the end of the Super Cannon."""
    return _explodes(_CANNON, (16, 9), 0x70, 0x10)


def the_cpu_explodes() -> Cutscene:
    """49: the CPU of the Giant is gone."""
    floor = Effect(Kind.TILES, 380, 0, (8, 9, 2, 2, *[0x1501] * 16))
    return _explodes(_CPU, (9, 13), 0x60, 0x48, floor)


def cids_bomb() -> Cutscene:
    """58: Cid closes the way below."""
    return _explodes(_TOWER, (9, 9), 0x70, 0x70)


SCENES = {
    2: bomb_ring, 4: titans_earthquake, 6: healing, 7: the_mist_gathers, 8: the_village_burns,
    12: the_castle_is_hit, 14: the_way_below, 30: the_cannon_explodes, 49: the_cpu_explodes,
    51: from_above, 54: cannon_at_the_tanks, 58: cids_bomb,
}  # fmt: skip
