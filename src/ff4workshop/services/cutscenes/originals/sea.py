"""The original cutscenes with Leviathan and the Lunar Whale."""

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
)
from ff4workshop.services.cutscenes.kinds import FLASHING
from ff4workshop.services.cutscenes.originals.parts import (
    CENTRE,
    LEVIATHAN,
    OVERWORLD,
    SHIP,
    STILL,
    TAIL,
    WATER,
    WATER_2,
    WHALE,
    WHIRL_BACK,
    WHIRL_FRONT,
    actor,
    here,
    still,
    tile,
)

_AT_SEA = 168, 144
_PARKED_SHIP, _PARKED_WHALE = 4, 3
_MYSIDIA = 150, 202
_TAIL = (
    0x74, 0x73, 0x71, 0x6F, 0x6C, 0x6A, 0x69, 0x68, 0x68, 0x69, 0x6A, 0x6C, 0x6F, 0x71, 0x73, 0x74,
)  # fmt: skip


def _at_sea(length: int, actors: tuple[Actor, ...], **more) -> Cutscene:
    more.setdefault("camera", (CameraKey(0, *tile(*_AT_SEA)),))
    return Cutscene(length, actors=actors, start=Start.CUT, end=End.STAY, map_song=False, **more)


def leviathans_tail() -> Cutscene:
    """15: something swims in front of the ship."""
    keys = [
        Key(max(i * 16 - 1, 0), 40, y, STILL, Turn.RIGHT if i & 4 else Turn.LEFT)
        for i, y in enumerate(_TAIL * 2)
    ]
    return _at_sea(512, (
        still(WATER, 40, 112), still(WHIRL_FRONT, 16, 88), actor(TAIL, *keys),
        still(SHIP, CENTRE, CENTRE), still(WHIRL_BACK, 16, 88),
    ))  # fmt: skip


def _waves(x: int, move: int, length: int) -> list[Actor]:
    return [
        actor(kind, Key(0, x + i * 16, 112), Key(length, x + i * 16 + move, 112))
        for i, kind in enumerate((WATER, WATER_2) * 2)
    ]


def leviathan_appears() -> Cutscene:
    """16: Leviathan comes out of the water."""
    return _at_sea(512, (
        *_waves(16, 0, 512), still(WHIRL_FRONT, 16, 88),
        actor(LEVIATHAN, Key(0, 16, 120), Key(256, 16, 104)),
        still(SHIP, CENTRE, CENTRE), still(WHIRL_BACK, 16, 88),
    ))  # fmt: skip


def the_ship_sinks() -> Cutscene:
    """17: the ship turns around and around in the whirlpool."""
    x, y = tile(*_AT_SEA)
    turns = [Key(time, CENTRE, CENTRE, STILL, Turn(time // 8 % 4)) for time in range(0, 256, 8)]
    whirl = Key(0, 16, 88), Key(256, 80, 88)
    return _at_sea(
        256,
        (*_waves(16, 64, 256), actor(WHIRL_FRONT, *whirl),
         actor(LEVIATHAN, Key(0, 16, 104), Key(128, 48, 120), Key(256, 80, 120)),
         actor(SHIP, *turns), actor(WHIRL_BACK, *whirl)),
        camera=(CameraKey(0, x, y), CameraKey(256, x - 128, y)),
        effects=(Effect(Kind.PARK, 255, 0, (_PARKED_SHIP, 0, 0, 0, OVERWORLD, 0)),),
    )  # fmt: skip


def _at_mysidia(
    length: int, *actors: Actor, splash: tuple[Actor, ...] = (), effects: tuple[Effect, ...] = ()
) -> Cutscene:  # fmt: skip
    """The front half of the whirlpool hides what is still under water."""
    front, back = still(WHIRL_FRONT, 88, 96), still(WHIRL_BACK, 88, 96)
    return here(length, _MYSIDIA, (*splash, front, *actors, back), effects, zoom=0)


def _splash(start: int, end: int) -> tuple[Actor, ...]:
    return tuple(
        still(kind, x, 120, start=start, until=end) for kind, x in ((WATER, 104), (WATER_2, 120))
    )


def the_whale_rises() -> Cutscene:
    """31: the Lunar Whale comes out of the sea."""
    whale = actor(WHALE, Key(400, CENTRE, 137, turn=Turn.LEFT), Key(968, CENTRE, 66),
                  colours=FLASHING)  # fmt: skip
    return _at_mysidia(1200, whale, splash=_splash(0, 688))


def whirlpool() -> Cutscene:
    """41: the sea starts to turn."""
    return _at_mysidia(384)


def the_whale_is_there() -> Cutscene:
    """42: the Lunar Whale stops flashing, and can be used."""
    x, y = 150, 199
    return _at_mysidia(
        509,
        still(WHALE, CENTRE, 69, blinks=True),
        still(WHALE, CENTRE, 69, colours=FLASHING, until=255),
        effects=(Effect(Kind.FLASH, 255, 32), Effect(Kind.FLASH, 259, 32),
                 Effect(Kind.PARK, 508, 0, (_PARKED_WHALE, 1, x, y, OVERWORLD, 0))),
    )  # fmt: skip


def the_whale_sinks() -> Cutscene:
    """53: it goes back into the sea."""
    whale = actor(WHALE, Key(0, CENTRE, 65, turn=Turn.LEFT), Key(576, CENTRE, 137),
                  colours=FLASHING)  # fmt: skip
    return _at_mysidia(576, whale, splash=_splash(288, 576))


SCENES = {
    15: leviathans_tail, 16: leviathan_appears, 17: the_ship_sinks, 31: the_whale_rises,
    41: whirlpool, 42: the_whale_is_there, 53: the_whale_sinks,
}  # fmt: skip
