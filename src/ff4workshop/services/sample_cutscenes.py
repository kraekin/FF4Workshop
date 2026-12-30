"""Ready-made cutscenes for the test sheets."""

from dataclasses import replace

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import (
    GREEN,
    ON_MAP,
    RED,
    RING,
    ROOM,
    SPIRAL,
    Actor,
    Angle,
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
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.kinds import PARTY, object_kinds
from ff4workshop.services.cutscenes.setting_list import settings_of

_ENTERPRISE, _RED_WING, _WHALE, _TANK, _GIANT = 1, 2, 5, 9, 13
_SPARKLE = 21
_PARTY, _PARTY_CHEERS = 31, 33
_PARKED_ENTERPRISE = 1
_AIRSHIP, _RED_WINGS, _MOON, _BATTLE, _TROUBLE = 24, 44, 49, 26, 31
_BLAST, _BOOM = 47, 35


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
        angle=Angle.WHALE,
        actors=(whale, stars),
        effects=(*_fades(length), Effect(Kind.SONG, 0, 0, (_MOON,)),
                 Effect(Kind.FADE_SONG, 260)),
        end=End.DARK,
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


def village() -> Cutscene:
    """After a battle, strange things happen in the Village Mist, where the party is."""
    length = 420
    places = 60, 60, 4, 2, 2, 0, 0, 190, 150, 2, 2
    return Cutscene(
        length, (CameraKey(0, *_tile(8, 16)),), ROOM, room=1, start=Start.HERE, end=End.STAY,
        battle=0,
        effects=(
            Effect(Kind.LIGHTS, 0, 240, (SPIRAL, 112, 104, _SPARKLE, 31, 8, 100, 10, 2)),
            Effect(Kind.TINT, 60, 180, (RED | GREEN, 0, 16, 0)),
            Effect(Kind.TINT, 385, 30, (RED | GREEN, 16, 0, 0)), Effect(Kind.FLASH, 240, 3),
            Effect(Kind.EXPLOSIONS, 240, 150, places), Effect(Kind.QUAKE, 240, 120, (0,)),
            Effect(Kind.SOUND, 240, 0, (_BOOM,)), Effect(Kind.SOUND, 300, 0, (_BOOM,)),
        ),
    )  # fmt: skip


def landing() -> Cutscene:
    """The Enterprise comes down next to the party, and is still there afterwards."""
    ship = _actor(
        _ENTERPRISE, Key(0, 280, 80), Key(120, 144, 80, Way.WAIT, Turn.LEFT),
        Key(140, 144, 80, turn=Turn.LEFT), Key(172, 144, 112, turn=Turn.LEFT),
        shadow=38, shadow_stays=True,
    )  # fmt: skip
    return Cutscene(
        200, (CameraKey(0, *_tile(100, 160)),), actors=(ship,), start=Start.HERE, end=End.STAY,
        effects=(Effect(Kind.PARK, 199, 0, (_PARKED_ENTERPRISE, 1, 102, 160, 0, 0)),),
    )  # fmt: skip


def lookout() -> Cutscene:
    """The party sees the world from above, with quiet music, until somebody presses a button."""
    x, y = _tile(100, 160)
    party = Actor(_PARTY, PARTY, (
        Key(0, x, y, Way.WAIT, Turn.RIGHT), Key(30, x, y, Way.WAIT, Turn.LEFT),
        Key(60, x, y, Way.WAIT, Turn.DOWN),
    ), until=90, on_ground=True, name="Party looks around")  # fmt: skip
    cheers = Actor(_PARTY_CHEERS, PARTY, (Key(90, x, y),), until=150, on_ground=True,
                   name="Party cheers")  # fmt: skip
    return Cutscene(
        400,
        (CameraKey(0, x, y), CameraKey(150, x, y, 0, Way.SOFT), CameraKey(260, x, y, 32),
         CameraKey(270, x, y, 32, Way.SOFT), CameraKey(390, x, y)),
        angle=Angle.ABOVE,
        actors=(party, cheers),
        effects=(Effect(Kind.VOLUME, 150, 0, (0,)), Effect(Kind.BUTTON, 262),
                 Effect(Kind.VOLUME, 270, 0, (1,))),
        start=Start.HERE, end=End.STAY,
    )  # fmt: skip


def floor() -> Cutscene:
    """In Baron Castle the floor, which is map layer 2, moves away under the party."""
    return Cutscene(
        300, (CameraKey(0, *_tile(14, 5)),), ROOM, room=43, start=Start.HERE, end=End.DARK,
        effects=(
            Effect(Kind.LAYER, 40, 160, (0, 0, -300, 0, 0)),
            Effect(Kind.QUAKE, 40, 160, (0,)), Effect(Kind.SOUND, 40, 0, (_BOOM,)),
            Effect(Kind.LAYER, 200, 60, (-300, 0, -300, 0, 1)),
            Effect(Kind.FADE_OUT, 260, 40),
        ),
    )  # fmt: skip


def edges() -> Cutscene:
    """Explosions over Baron, which the camera leaves behind. At the end it jumps a little."""
    x, y = _tile(102, 157)
    camera = ((0, 0), (130, 0), (240, 800), (270, 800), (380, 0), (430, 0), (450, 8), (470, 0))
    keys = tuple(
        CameraKey(time, x + right, y, 0, Way.WAIT if time in (380, 430, 450) else Way.STEADY)
        for time, right in camera
    )
    blasts = Effect(Kind.EXPLOSIONS, 90, 290, (x + 8, y + 8, 8, 0, 0, 0, RING | ON_MAP))
    return Cutscene(520, keys, effects=(*_fades(520), blasts))


def town() -> Cutscene:
    """In the Town of Baron, where the party is."""
    return Cutscene(
        200, (CameraKey(0, *_tile(16, 26)),), ROOM, start=Start.HERE, end=End.STAY
    )  # fmt: skip


_SCENES = {
    one.__name__: one
    for one in (
        arrival, ambush, tanks, moon, fleet, giant, village, landing, lookout, floor, edges, town,
    )
}  # fmt: skip


class CutsceneEdits:
    def __init__(self, book: CutsceneBook) -> None:
        self._book = book

    def make(self, what: str, name: str) -> int:
        """Add one of these cutscenes, and give its number."""
        return self._book.new(_SCENES[what](), name)

    def like(self, original: int, name: str) -> int:
        """The editor's version of an original cutscene, as a new one."""
        number = self._book.copy(original)
        self._book.rename(number, name)
        return number

    def whale_passes(self, original: int) -> None:
        """Change an original cutscene: the Big Whale flies along."""
        scene = self._book.scene(original)
        whale = _actor(_WHALE, Key(80, -40, 150), Key(500, 280, 150), shadow=24)
        self._book.put(original, replace(scene, actors=(*scene.actors, whale)), "Add the whale")

    def tiles(self, number: int, start: int, place: list[int], like: list[int]) -> None:
        """Change tiles, X, Y, across and down, to one from another place of the map."""
        scene, (x, y) = self._book.scene(number), like
        tiles = self._book.pictures.map_tiles(scene)
        game_map, count = tiles.scene.map, place[2] * place[3]
        tile = game_map.layer1[y * game_map.grid.width + x]
        pieces = tiles.pieces(*place[2:], bytes((tile,)) * count)
        effect = Effect(Kind.TILES, start, 0, (*place, *pieces))
        new = replace(scene, effects=(*scene.effects, effect))
        self._book.put(number, new, "Change map tiles")

    def silent(self, number: int) -> None:
        """Without its music, so that the one of the map goes on."""
        scene = self._book.scene(number)
        rest = tuple(one for one in scene.effects if one.kind is not Kind.SONG)
        self._book.put(number, replace(scene, effects=rest, map_song=False), "Take the music out")

    def set(self, number: int, values: dict[str, int]) -> None:
        """Change settings of an original cutscene that has no timeline, by their keys."""
        for setting in settings_of(number):
            if setting.key in values:
                self._book.set(number, setting, values[setting.key])
        if wrong := values.keys() - {one.key for one in settings_of(number)}:
            raise DataError(f"Cutscene {number} has no {', '.join(sorted(wrong))}")
