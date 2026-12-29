"""The original cutscenes with the Giant of Bab-il."""

from ff4workshop.model.cutscene import (
    BLUE,
    GREEN,
    RING,
    Actor,
    CameraKey,
    Cutscene,
    Effect,
    End,
    Key,
    Kind,
    Turn,
)
from ff4workshop.services.cutscenes.kinds import WHITE
from ff4workshop.services.cutscenes.originals.parts import (
    BOOM,
    ENTERPRISE,
    GIANT,
    STILL,
    TANK,
    actor,
    blast_place,
    blasts,
    fade_out,
    here,
    sounds,
    still,
    tile,
)

_FIRST, _LAST = (34, 221), (34, 227)
_X, _Y = 96, 80
_WALKS, _CYCLE, _STEP = 254, 759, 128
"""When the Giant walks for the first time, how long until it does so again, and a step."""
_FOOT, _SONG, _SWITCH = 0x48, 0x2C, 66
_TANKS = (80, 176), (98, 192), (116, 176), (134, 192)
_SHIPS = (176, 24), (200, 56), (176, 88), (200, 120)
_LEFT_FOOT, _RIGHT_FOOT, _BOTH = Turn.LEFT, Turn.RIGHT, Turn.UP


def the_giant_appears() -> Cutscene:
    """33: it walks, and burns everything around it three times."""
    x, y = tile(*_FIRST)
    camera, poses, whites = [CameraKey(0, x, y, 0, STILL)], [], []
    effects = [Effect(Kind.SWITCH, 254, 0, (_SWITCH, 0))]
    for number in range(3):
        start = _WALKS + number * _CYCLE
        stands = start + _STEP * 3
        for i, foot in enumerate((_LEFT_FOOT, _RIGHT_FOOT, _LEFT_FOOT, _BOTH)):
            poses.append(Key(start + _STEP * i, _X, _Y, STILL, foot))
        for step in (start + _STEP, start + _STEP * 2):
            camera += CameraKey(step, x, y), CameraKey(step + 16, x, y + 16, 0, STILL)
            y += 16
            effects += *sounds(_FOOT, step + 15), Effect(Kind.QUAKE, step, 32, (1,))
        whites.append(still(GIANT, _X, _Y, _BOTH, stands + 31, colours=WHITE, until=stands + 63))
        fire = stands + 63
        effects += (
            Effect(Kind.TINT, stands, 32, (BLUE | GREEN, 0, 31, 0)),
            Effect(Kind.EXPLOSIONS, fire, 280, (112, 112, 4, 0, 0, 0, RING)),
            Effect(Kind.SHAKE, fire, 281), *sounds(BOOM, fire),
            Effect(Kind.FLASH, fire + 256, 1),
            Effect(Kind.TINT, fire + 281, 32, (BLUE | GREEN, 31, 0, 0)),
        )  # fmt: skip
    appears = still(GIANT, _X, _Y, _LEFT_FOOT, colours=WHITE, until=_WALKS, blinks=True)
    return here(
        2532, _FIRST, (*whites, appears, actor(GIANT, *poses)), tuple(effects),
        camera=tuple(camera),
    )  # fmt: skip


def _battle(
    length: int, tanks: list[Actor], ships: list[Actor], *effects: Effect, end: End = End.STAY
) -> Cutscene:
    giant = still(GIANT, _X, _Y, _LEFT_FOOT)
    return here(length, _LAST, (giant, *ships, *tanks), effects, zoom=0, end=end)


def _tanks() -> list[Actor]:
    return [still(TANK, *place, Turn.UP) for place in _TANKS]


def _ships(count: int = 4) -> list[Actor]:
    return [still(ENTERPRISE, *place, shadow=24, shadow_faint=True) for place in _SHIPS[:count]]


def _hit(start: int, length: int) -> Effect:
    """Two explosions on the Giant."""
    return blasts(start, length, 2, blast_place(0x60, 0x60, 2, 2))


def tanks_come() -> Cutscene:
    """34: the tanks of the Dwarves come from the south."""
    tanks = [
        actor(TANK, Key(0, x, y + 48, STILL, Turn.UP), Key(132, x, y + 48), Key(324, x, y))
        for x, y in _TANKS
    ]
    song = Effect(Kind.SONG, 128, 0, (_SONG,))
    return _battle(320, tanks, [], _hit(0, 64), *sounds(BOOM, 8), song,
                   Effect(Kind.FLASH, 8, 1))  # fmt: skip


def airships_come() -> Cutscene:
    """35: and airships from the east."""
    ships = [
        actor(
            ENTERPRISE,
            Key(128, x + 80, y, turn=Turn.LEFT),
            Key(448, x, y),
            shadow=24,
            shadow_faint=True,
        )
        for x, y in _SHIPS
    ]
    return _battle(448, _tanks(), ships, _hit(0, 160), *sounds(BOOM, 8))


def the_battle() -> Cutscene:
    """36: all of them fight."""
    places = (
        blast_place(0x70, 0x58, 2, 2), blast_place(0xC0, 0x40, 2, 1),
        blast_place(0x70, 0x58, 2, 2), blast_place(0x60, 0xB0, 1, 2),
    )  # fmt: skip
    return _battle(512, _tanks(), _ships(), blasts(0, 543, 4, *places),
                   *sounds(BOOM, *range(0, 512, 64)))  # fmt: skip


def an_airship_goes_down() -> Cutscene:
    """37: one of the airships leaves the others."""
    falls = actor(ENTERPRISE, Key(0, 200, 120, turn=Turn.LEFT), Key(32, 200, 152),
                  shadow=24, shadow_faint=True, until=32)  # fmt: skip
    goes_on = actor(ENTERPRISE, Key(32, 200, 152, turn=Turn.LEFT), Key(64, 200, 168),
                    shadow=24, shadow_faint=True, shadow_stays=True)  # fmt: skip
    return _battle(64, _tanks(), [*_ships(3), falls, goes_on])


def an_airship_comes_near() -> Cutscene:
    """38: it flies below the Giant."""
    ship = actor(ENTERPRISE, Key(0, 200, 168, turn=Turn.LEFT), Key(32, 200, 152),
                 Key(128, 104, 152), shadow=8, shadow_faint=True, shadow_stays=True)  # fmt: skip
    return _battle(128, _tanks(), [*_ships(3), ship])


def into_the_giant() -> Cutscene:
    """39: and into it."""
    ship = actor(ENTERPRISE, Key(0, 104, 168), Key(48, 104, 120))
    return _battle(48, _tanks(), [*_ships(3), ship], fade_out(33, 15), end=End.BLACK)


def the_giant_explodes() -> Cutscene:
    """64: the end of the Giant."""
    fire = blasts(0, 415, 4, blast_place(0x70, 0x58, 3, 3))
    return _battle(384, _tanks(), _ships(), fire, *sounds(BOOM, *range(0, 384, 64)),
                   fade_out(369, 15), end=End.BLACK)  # fmt: skip


SCENES = {
    33: the_giant_appears, 34: tanks_come, 35: airships_come, 36: the_battle,
    37: an_airship_goes_down, 38: an_airship_comes_near, 39: into_the_giant,
    64: the_giant_explodes,
}  # fmt: skip
