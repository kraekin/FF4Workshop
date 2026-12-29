"""Ready-made cutscenes for the test sheets."""

from dataclasses import replace

from ff4workshop.model.cutscene import (
    Actor,
    CameraKey,
    Cutscene,
    Effect,
    Key,
    Kind,
    Turn,
    Way,
)
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.kinds import object_kinds

_ENTERPRISE, _RED_WING, _WHALE, _TANK, _GIANT = 1, 2, 5, 9, 13
_SPARKLE = 21
_AIRSHIP, _RED_WINGS, _MOON, _BATTLE, _TROUBLE = 24, 44, 49, 26, 31
_BLAST = 47


def _tile(x: float, y: float) -> tuple[int, int]:
    return round(x * 16), round(y * 16)


def _actor(kind: int, *keys: Key, **more) -> Actor:
    return Actor(kind, object_kinds()[kind].colours, keys, **more)


def _fades(length: int) -> tuple[Effect, ...]:
    return Effect(Kind.FADE_IN, 0, 30), Effect(Kind.FADE_OUT, length - 40, 40)


def arrival() -> Cutscene:
    """The Red Wings come home to Baron, seen from higher and higher up."""
    length = 540
    fleet = []
    for i, (x, y) in enumerate(((150, 100), (118, 78), (118, 122), (86, 56), (86, 144))):
        fleet.append(_actor(
            _RED_WING, Key(20 + i * 12, x - 230, y, Way.SOFT), Key(200 + i * 12, x, y),
            Key(420, x, y, Way.SOFT), Key(530, x + 200, y), shadow=28,
        ))  # fmt: skip
    return Cutscene(
        length,
        (CameraKey(0, *_tile(68, 150), 0, Way.SOFT), CameraKey(400, *_tile(102, 157), 10),
         CameraKey(470, *_tile(102, 157), 10)),
        actors=tuple(fleet),
        effects=(*_fades(length), Effect(Kind.SONG, 0, 0, (_RED_WINGS,))),
    )  # fmt: skip


def ambush() -> Cutscene:
    """The Enterprise is chased and hit, with shaking, flashes and explosions."""
    length = 480
    chase = [
        _actor(_RED_WING, Key(60 + i * 20, -40, y), Key(200 + i * 20, x, y),
               Key(330, x - 10, y + 6, Way.SOFT), Key(440, -60, y))
        for i, (x, y) in enumerate(((30, 60), (10, 104), (30, 148)))
    ]  # fmt: skip
    hero = _actor(
        _ENTERPRISE, Key(0, 60, 104, Way.SOFT), Key(160, 150, 104),
        Key(240, 156, 100), Key(250, 146, 110), Key(260, 156, 102), Key(330, 150, 104, Way.SOFT),
        Key(440, 290, 40), shadow=30,
    )  # fmt: skip
    return Cutscene(
        length,
        (CameraKey(0, *_tile(130, 90)), CameraKey(470, *_tile(190, 80))),
        actors=(hero, *chase),
        effects=(
            *_fades(length), Effect(Kind.SONG, 0, 0, (_BATTLE,)),
            Effect(Kind.EXPLOSIONS, 210, 110, (156, 112, 4, 2, 2, 0, 0)),
            Effect(Kind.SOUND, 214, 0, (_BLAST,)), Effect(Kind.SOUND, 320, 0, (0,)),
            Effect(Kind.SHAKE, 214, 80), Effect(Kind.FLASH, 214, 20),
        ),
    )  # fmt: skip


def tanks() -> Cutscene:
    """Dwarf tanks on the ground of the underground, while the camera moves over them."""
    length = 420
    lines = []
    for i in range(4):
        x, y = _tile(44 + (i % 2) * 2, 34 + i * 2)
        lines.append(_actor(
            _TANK, Key(0, x, y), Key(300, x + 16 * 9, y), on_ground=True, name=f"Tank {i + 1}"
        ))  # fmt: skip
    ship = _actor(_RED_WING, Key(120, 260, 30, Way.SOFT), Key(300, 60, 60), Key(400, -60, 50))
    return Cutscene(
        length,
        (CameraKey(0, *_tile(47, 38), 0, Way.SOFT), CameraKey(330, *_tile(56, 38), 8)),
        world=1,
        actors=(ship, *lines),
        effects=(
            *_fades(length), Effect(Kind.SONG, 0, 0, (_TROUBLE,)),
            Effect(Kind.EXPLOSIONS, 220, 130, (150, 130, 4, 1, 2, 1, 0)),
        ),
    )  # fmt: skip


def moon() -> Cutscene:
    """The Lunar Whale leaves the moon. The screen stays dark, for a new place."""
    length = 420
    whale = _actor(
        _WHALE, Key(0, 120, 110, Way.WAIT, Turn.DOWN), Key(90, 120, 110, Way.SOFT, Turn.LEFT),
        Key(200, 60, 80, Way.SOFT, Turn.UP), Key(380, 60, -60), shadow=20,
    )  # fmt: skip
    stars = _actor(_SPARKLE, Key(60, 90, 90, Way.WAIT), Key(100, 150, 130, Way.WAIT),
                   Key(140, 80, 140), until=200)  # fmt: skip
    return Cutscene(
        length,
        (CameraKey(0, *_tile(28, 22), 0, Way.SOFT), CameraKey(380, *_tile(28, 16), 32)),
        world=2,
        far=True,
        actors=(whale, stars),
        effects=(*_fades(length), Effect(Kind.SONG, 0, 0, (_MOON,)),
                 Effect(Kind.FADE_SONG, 260)),
        stays_dark=True,
    )  # fmt: skip


def fleet() -> Cutscene:
    """Twenty ships, a moving camera and explosions at the same time."""
    length = 480
    ships = [
        _actor(_RED_WING if i % 3 else _ENTERPRISE,
               Key(i * 4, -30 - (i % 5) * 8, 24 + i % 5 * 38 + i // 5 * 6),
               Key(300 + i * 4, 40 + i // 5 * 48, 24 + i % 5 * 38 + i // 5 * 6, Way.SOFT),
               Key(470, 300 + i // 5 * 20, 24 + i % 5 * 38))
        for i in range(20)
    ]  # fmt: skip
    return Cutscene(
        length,
        (CameraKey(0, *_tile(150, 60)), CameraKey(470, *_tile(200, 90), 12)),
        actors=tuple(ships),
        effects=(*_fades(length), Effect(Kind.SONG, 0, 0, (_AIRSHIP,)),
                 Effect(Kind.EXPLOSIONS, 180, 200, (128, 112, 8, 0, 0, 0, 0)),
                 Effect(Kind.SHAKE, 180, 60)),
    )  # fmt: skip


def giant() -> Cutscene:
    """The Giant of Bab-il walks over the map, in a ring of explosions."""
    length = 420
    x, y = _tile(102, 170)
    walker = _actor(_GIANT, Key(0, x, y - 60), Key(260, x, y - 10), on_ground=True)
    return Cutscene(
        length,
        (CameraKey(0, x, y - 40), CameraKey(400, x, y - 20, 4)),
        actors=(walker,),
        effects=(*_fades(length), Effect(Kind.EXPLOSIONS, 250, 130, (128, 120, 8, 1, 1, 0, 1)),
                 Effect(Kind.SHAKE, 250, 130)),
    )  # fmt: skip


_SCENES = {one.__name__: one for one in (arrival, ambush, tanks, moon, fleet, giant)}


class CutsceneEdits:
    def __init__(self, book: CutsceneBook) -> None:
        self._book = book

    def make(self, what: str, name: str) -> int:
        """Add one of these cutscenes, and give its number."""
        return self._book.new(_SCENES[what](), name)

    def silent(self, number: int) -> None:
        """Without its music, so that the one of the map goes on."""
        scene = self._book.scene(number)
        rest = tuple(one for one in scene.effects if one.kind is not Kind.SONG)
        self._book.put(number, replace(scene, effects=rest, map_song=False), "Take the music out")
