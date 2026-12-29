"""How a cutscene is stored in a project. The ROM has another form, for the game to play."""

import struct

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import (
    ROOM,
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
    has_right_values,
)

_VERSION = 2
_HEAD = struct.Struct("<BBHBBBB")
_MORE = struct.Struct("<BBHH")
"""How it starts and ends, the map, and the battle. Version 1 does not have this."""
_CAMERA = struct.Struct("<HiiBB")
_ACTOR = struct.Struct("<BBHBBBB")
_KEY = struct.Struct("<HiiBB")
_EFFECT = struct.Struct("<BHH")
_VALUE = struct.Struct("<i")
_WHALE, _VEHICLES, _DARK, _SONG, _ABOVE = 1, 2, 4, 8, 16
_ANGLES = 0, _WHALE, _ABOVE
_ON_GROUND, _SHADOW_STAYS, _BLINKS, _SHADOW_FAINT = 1, 2, 4, 8
_MOST = 0xFF
_PEACE = 0xFFFF
_OLD_VALUES = {Kind.EXPLOSIONS: 7, Kind.SOUND: 1, Kind.SONG: 1}
"""How many values the effects of version 1 have. Each is one byte."""


def pack_cutscene(scene: Cutscene) -> bytes:
    flags = _ANGLES[scene.angle] | _VEHICLES * scene.vehicles | _SONG * scene.map_song
    points = max(map(len, (scene.camera, *(actor.keys for actor in scene.actors))))
    if points > _MOST:
        raise DataError(f"There are too many points. An object can have {_MOST}")
    if max(len(scene.actors), len(scene.effects)) > _MOST:
        raise DataError(f"There are too many. A cutscene can have {_MOST} objects and effects")
    try:
        parts = [
            _HEAD.pack(
                _VERSION, scene.world, scene.length, flags, len(scene.camera), len(scene.actors),
                len(scene.effects),
            ),
            _MORE.pack(
                scene.start, scene.end, scene.room,
                _PEACE if scene.battle is None else scene.battle,
            ),
        ]  # fmt: skip
        parts += [_CAMERA.pack(k.time, k.x, k.y, k.zoom, k.way) for k in scene.camera]
        for actor in scene.actors:
            name = actor.name.encode("utf-8")
            look = (
                _ON_GROUND * actor.on_ground
                | _SHADOW_STAYS * actor.shadow_stays
                | _BLINKS * actor.blinks
                | _SHADOW_FAINT * actor.shadow_faint
            )
            parts.append(
                _ACTOR.pack(
                    actor.kind, actor.colours, actor.until, look, actor.shadow,
                    len(name), len(actor.keys),
                )
            )  # fmt: skip
            parts.append(name)
            parts += [_KEY.pack(k.time, k.x, k.y, k.way, k.turn) for k in actor.keys]
        for effect in scene.effects:
            if not has_right_values(effect):
                raise DataError("An effect of the cutscene has a wrong number of values")
            parts.append(_EFFECT.pack(effect.kind, effect.start, effect.length))
            parts.append(len(effect.values).to_bytes(2, "little"))
            parts += map(_VALUE.pack, effect.values)
    except (struct.error, ValueError) as error:
        raise DataError("Something in the cutscene is too long, or too far away") from error
    return b"".join(parts)


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data, self.at = data, 0

    def take(self, form: struct.Struct) -> tuple:
        return form.unpack(self.bytes(form.size))

    def bytes(self, size: int) -> bytes:
        found = self.data[self.at : self.at + size]
        if len(found) != size:
            raise DataError("The cutscene is cut short")
        self.at += size
        return found


def unpack_cutscene(data: bytes) -> Cutscene:
    source = _Reader(data)
    version, world, length, flags, cameras, actors, effects = source.take(_HEAD)
    if not 1 <= version <= _VERSION:
        raise DataError("The cutscene was made with a newer version of FF4Workshop")
    start, end, room, battle = Start.FADE, End.BACK, 0, _PEACE
    if version > 1:
        start, end, room, battle = source.take(_MORE)
    elif flags & _DARK:
        end = End.DARK
    effect = _effect if version > 1 else _old_effect
    try:
        scene = Cutscene(
            length=length,
            camera=tuple(_camera(source) for _ in range(cameras)),
            world=world,
            angle=Angle(_ANGLES.index(flags & (_WHALE | _ABOVE))),
            actors=tuple(_actor(source) for _ in range(actors)),
            effects=tuple(effect(source) for _ in range(effects)),
            vehicles=bool(flags & _VEHICLES),
            end=End(end),
            map_song=bool(flags & _SONG),
            start=Start(start),
            room=room,
            battle=None if battle == _PEACE else battle,
        )
    except ValueError as error:
        raise DataError(f"The cutscene cannot be read: {error}") from error
    if source.at != len(data) or not scene.camera or world > ROOM:
        raise DataError("The cutscene cannot be read")
    if not all(map(has_right_values, scene.effects)):
        raise DataError("The cutscene cannot be read")
    return scene


def _camera(source: _Reader) -> CameraKey:
    time, x, y, zoom, way = source.take(_CAMERA)
    return CameraKey(time, x, y, zoom, Way(way))


def _actor(source: _Reader) -> Actor:
    kind, colours, until, look, shadow, name, keys = source.take(_ACTOR)
    text = source.bytes(name).decode("utf-8", "replace")
    if not keys:
        raise DataError("An object of the cutscene is nowhere")
    found = []
    for _ in range(keys):
        time, x, y, way, turn = source.take(_KEY)
        found.append(Key(time, x, y, Way(way), Turn(turn)))
    return Actor(
        kind, colours, tuple(found), until, bool(look & _ON_GROUND), shadow, text,
        bool(look & _SHADOW_STAYS), bool(look & _SHADOW_FAINT), bool(look & _BLINKS),
    )  # fmt: skip


def _effect(source: _Reader) -> Effect:
    kind, start, length = source.take(_EFFECT)
    count = int.from_bytes(source.bytes(2), "little")
    return Effect(Kind(kind), start, length, tuple(source.take(_VALUE)[0] for _ in range(count)))


def _old_effect(source: _Reader) -> Effect:
    kind, start, length = source.take(_EFFECT)
    return Effect(Kind(kind), start, length, tuple(source.bytes(_OLD_VALUES.get(kind, 0))))
