"""The original cutscenes with airships."""

from ff4workshop.model.cutscene import (
    Actor,
    CameraKey,
    Cutscene,
    Effect,
    End,
    Key,
    Kind,
    Start,
    Turn,
    Way,
)
from ff4workshop.services.cutscenes.originals.parts import (
    BOOM,
    CENTRE,
    ENTERPRISE,
    FALCON,
    HIGH,
    LONG_EXPLOSION,
    OVERWORLD,
    RED_WING,
    STILL,
    TANK,
    UNDERGROUND,
    actor,
    blast_place,
    blasts,
    enterprise,
    fade_in,
    fade_out,
    here,
    sounds,
    still,
    tile,
)

_FLEET = ((112, 88), (100, 100), (124, 100), (84, 116), (140, 116))
_PARKED_ENTERPRISE = 1
_RED_WINGS, _FIRE_SONG = 0x3E, 0x23
_NEAR_ZOT = 36, 83


def red_wings_fly_home() -> Cutscene:
    """0: five airships over the sea."""
    x, y = tile(225, 254)
    return Cutscene(
        848,
        (CameraKey(0, x, y, HIGH, STILL), CameraKey(128, x, y, HIGH),
         CameraKey(848, x, y - 720 * 4, HIGH)),
        actors=tuple(still(RED_WING, *place, Turn.UP, 128, shadow=24) for place in _FLEET),
        effects=(fade_in(128, 120), fade_out(724, 120)),
        start=Start.CUT, end=End.BLACK, map_song=False,
    )  # fmt: skip


def red_wings_land() -> Cutscene:
    """1: they reach Baron and go down."""
    x, baron = tile(101, 158)
    return Cutscene(
        576,
        (CameraKey(0, x, baron + 392 * 4, HIGH), CameraKey(392, x, baron, HIGH, STILL),
         CameraKey(456, x, baron, HIGH), CameraKey(576, x, baron, 0)),
        actors=tuple(
            actor(RED_WING, Key(0, x, y, STILL, Turn.UP), Key(456, x, y, turn=Turn.UP),
                  Key(576, x, y + 16), shadow=24, shadow_stays=True)
            for x, y in _FLEET
        ),
        effects=(fade_in(4, 120), Effect(Kind.FADE_SONG, 456), fade_out(460, 120)),
        start=Start.CUT, end=End.BLACK, map_song=False,
    )  # fmt: skip


def red_wing_comes() -> Cutscene:
    """18: an airship comes to the Enterprise."""
    wing = actor(RED_WING, Key(0, 256, 88), Key(144, CENTRE, 88), shadow=24)
    return here(208, (102, 155), (*enterprise(), wing))


def red_wing_goes() -> Cutscene:
    """19: and leaves again."""
    wing = actor(RED_WING, Key(0, CENTRE, 88, STILL, Turn.LEFT), Key(80, CENTRE, 88),
                 Key(208, -16, 88), shadow=24)  # fmt: skip
    return here(208, (102, 155), (*enterprise(), wing))


def _rises(kind: int, y: int, start: int, end: int, shadow: int) -> Actor:
    keys = (Key(0, CENTRE, y, STILL, Turn.LEFT),) if start else ()
    return actor(kind, *keys, Key(start, CENTRE, y, turn=Turn.LEFT),
                 Key(end, CENTRE, y - (end - start)), shadow=shadow, shadow_stays=True)  # fmt: skip


def to_the_tower_of_zot() -> Cutscene:
    """20: the Enterprise and the Falcon rise into the tower."""
    ships = _rises(ENTERPRISE, 96, 80, 200, 16), _rises(FALCON, 88, 80, 200, 16)
    return here(200, _NEAR_ZOT, ships, (fade_out(185, 15),), end=End.BLACK)


def into_the_tower_of_zot() -> Cutscene:
    """43: the Enterprise rises into the tower."""
    ship = _rises(ENTERPRISE, 96, 0, 120, 24)
    return here(120, _NEAR_ZOT, (ship,), (fade_out(105, 15),), end=End.BLACK)


def out_of_the_tower_of_zot() -> Cutscene:
    """44: it comes down again."""
    ship = actor(ENTERPRISE, Key(0, CENTRE, -24, turn=Turn.LEFT), Key(120, CENTRE, 96),
                 shadow=144, shadow_stays=True)  # fmt: skip
    return here(120, _NEAR_ZOT, (ship,), (fade_in(0, 15),))


def _lands(start: int, end: int) -> tuple[Actor, Actor]:
    keys = (Key(0, CENTRE, 96, STILL, Turn.LEFT),) if start else ()
    ship = actor(ENTERPRISE, *keys, Key(start, CENTRE, 96, turn=Turn.LEFT), Key(end, CENTRE, 112),
                 shadow=22, shadow_stays=True)  # fmt: skip
    return ship, enterprise(hook_until=max(start, 3))[1]


def enterprise_lands() -> Cutscene:
    """21: the Enterprise lands, and the party gets out."""
    x, y = _NEAR_ZOT
    parked = (_PARKED_ENTERPRISE, 1, x, y, OVERWORLD, 1)
    return here(
        128, _NEAR_ZOT, _lands(0, 64), (Effect(Kind.PARK, 127, 0, parked),),
        camera=(CameraKey(0, *tile(x, y), HIGH), CameraKey(64, *tile(x, y), 0)),
    )  # fmt: skip


def enterprise_in_the_dwarf_castle() -> Cutscene:
    """59: the Enterprise flies to the castle of the dwarves and goes down."""
    x, y = tile(99, 16)
    return here(
        100, (99, 16), _lands(37, 100),
        camera=(CameraKey(0, x, y, HIGH), CameraKey(37, x - 37 * 8, y, HIGH),
                CameraKey(100, x - 100 * 8, y, 0)),
        world=UNDERGROUND,
    )  # fmt: skip


def _sways(length: int, middle: int) -> list[tuple[int, int, Way]]:
    """From side to side as a pendulum, which takes 128 screens."""
    times = [0, *range(16, length + 64, 64)]
    return [
        (time, middle + (13 if not time else 16 - 32 * ((time - 16) // 64 % 2)), Way.SOFT)
        for time in times
    ]


def chase_down() -> Cutscene:
    """23: an airship of the Red Wings follows the Enterprise to the south."""
    x, y = tile(48, 16)
    wing = actor(RED_WING, *(Key(t, at, 56, way, Turn.DOWN) for t, at, way in _sways(192, 112)),
                 shadow=24)  # fmt: skip
    return here(
        192, (48, 16), (*enterprise(Turn.DOWN), wing), (fade_out(177, 15),), end=End.BLACK,
        camera=(CameraKey(0, x, y, HIGH), CameraKey(192, x, y + 192 * 8, HIGH)),
        world=UNDERGROUND,
    )  # fmt: skip


def chase_right() -> Cutscene:
    """24: and to the east."""
    x, y = tile(24, 79)
    wing = actor(RED_WING, *(Key(t, 80, at, way, Turn.RIGHT) for t, at, way in _sways(182, 88)),
                 shadow=24)  # fmt: skip
    return here(
        182, (24, 79), (*enterprise(Turn.RIGHT), wing), (fade_out(167, 15),), end=End.BLACK,
        camera=(CameraKey(0, x, y, HIGH), CameraKey(182, x + 182 * 8, y, HIGH)),
        world=UNDERGROUND,
    )  # fmt: skip


def tanks_and_airships() -> Cutscene:
    """22: the party sees the Dwarves fight the Red Wings."""
    party = still(
        ENTERPRISE, CENTRE, 104, Turn.DOWN, colours=6, shadow=24, shadow_faint=True
    )  # fmt: skip
    wings = [
        actor(RED_WING, Key(0, x + 63, y), Key(63, x, y), shadow=24, shadow_faint=True)
        for x, y in ((192, 56), (192, 120), (216, 88), (216, 152))
    ]
    tanks = [
        actor(TANK, Key(0, x - 63, y), Key(63, x, y))
        for x, y in ((56, 72), (56, 136), (16, 104), (16, 184))
    ]
    return here(
        573, (100, 62), (party, *wings, *tanks),
        (Effect(Kind.SHAKE, 63, 510), blasts(63, 510, 8, blast_place(0x40, 0x40, 0, 0)),
         *sounds(BOOM, *range(109, 573, 64))),
        zoom=0, world=UNDERGROUND,
    )  # fmt: skip


def _burst(number: int) -> list[Actor]:
    """Three explosions where the airships are. The same three are used again later."""
    keys: list[list[Key]] = [[], [], []]
    for turn in range(number, 10, 4):
        time, x = 302 + 16 * turn, 136 - 8 * turn
        for own, (right, y) in zip(keys, ((32, 72), (16, 88), (32, 104)), strict=True):
            own += Key(time, x + right, y, STILL), Key(time + 48, -64, y, STILL)
    return [actor(LONG_EXPLOSION, *own) for own in keys]


_RUINS = (
    0xAD, 0xAE, 0xAF, 0xCB, 0xBC, 0xBD, 0xBE, 0xDB,
    0xE8, 0xE9, 0xEA, 0xBF, 0xF8, 0xF9, 0xFA, 0xFB,
)  # fmt: skip


def attack_on_damcyan() -> Cutscene:
    """3: the Red Wings destroy the castle."""
    place = 119, 62
    wings = [
        actor(RED_WING, Key(start, 256, y), Key(start + 544, -16, y))
        for start, y in ((62, 24), (94, 8), (94, 40))
    ]
    fire = [one for number in range(4) for one in _burst(number)]
    bombs = range(302, 462, 16)
    return here(
        705, place, (*fire, *wings),
        (Effect(Kind.SONG, 0, 0, (_RED_WINGS,)), Effect(Kind.SHAKE, 288, 160),
         *(Effect(Kind.FLASH, time, 1) for time in bombs), *sounds(BOOM, *bombs),
         Effect(Kind.TILES, 382, 0, (118, 57, 2, 2, *_RUINS)),
         Effect(Kind.SONG, 641, 0, (_FIRE_SONG,))),
        camera=(CameraKey(0, *tile(*place), 0), CameraKey(62, *tile(*place), HIGH, STILL),
                CameraKey(642, *tile(*place), HIGH), CameraKey(705, *tile(*place), 0)),
    )  # fmt: skip


SCENES = {
    0: red_wings_fly_home, 1: red_wings_land, 3: attack_on_damcyan, 18: red_wing_comes,
    19: red_wing_goes, 20: to_the_tower_of_zot, 21: enterprise_lands, 22: tanks_and_airships,
    23: chase_down, 24: chase_right, 43: into_the_tower_of_zot, 44: out_of_the_tower_of_zot,
    59: enterprise_in_the_dwarf_castle,
}  # fmt: skip
