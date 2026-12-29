"""How a cutscene is stored in a project. The ROM has another form, for the game to play."""

import struct

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import (
    VALUES,
    Actor,
    CameraKey,
    Cutscene,
    Effect,
    Key,
    Kind,
    Turn,
    Way,
)

_VERSION = 1
_HEAD = struct.Struct("<BBHBBBB")
_CAMERA = struct.Struct("<HiiBB")
_ACTOR = struct.Struct("<BBHBBBB")
_KEY = struct.Struct("<HiiBB")
_EFFECT = struct.Struct("<BHH")
_FAR, _VEHICLES, _DARK, _SONG = 1, 2, 4, 8
_MOST = 0xFF


def pack_cutscene(scene: Cutscene) -> bytes:
    flags = (
        _FAR * scene.far
        | _VEHICLES * scene.vehicles
        | _DARK * scene.stays_dark
        | _SONG * scene.map_song
    )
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
            )
        ]  # fmt: skip
        parts += [_CAMERA.pack(k.time, k.x, k.y, k.zoom, k.way) for k in scene.camera]
        for actor in scene.actors:
            name = actor.name.encode("utf-8")
            parts.append(
                _ACTOR.pack(
                    actor.kind, actor.colours, actor.until, actor.on_ground, actor.shadow,
                    len(name), len(actor.keys),
                )
            )  # fmt: skip
            parts.append(name)
            parts += [_KEY.pack(k.time, k.x, k.y, k.way, k.turn) for k in actor.keys]
        for effect in scene.effects:
            if len(effect.values) != VALUES.get(effect.kind, 0):
                raise DataError("An effect of the cutscene has a wrong number of values")
            parts.append(_EFFECT.pack(effect.kind, effect.start, effect.length))
            parts.append(bytes(effect.values))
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
    if version != _VERSION:
        raise DataError("The cutscene was made with a newer version of FF4Workshop")
    try:
        scene = Cutscene(
            length=length,
            camera=tuple(_camera(source) for _ in range(cameras)),
            world=world,
            far=bool(flags & _FAR),
            actors=tuple(_actor(source) for _ in range(actors)),
            effects=tuple(_effect(source) for _ in range(effects)),
            vehicles=bool(flags & _VEHICLES),
            stays_dark=bool(flags & _DARK),
            map_song=bool(flags & _SONG),
        )
    except ValueError as error:
        raise DataError(f"The cutscene cannot be read: {error}") from error
    if source.at != len(data) or not scene.camera or world > 2:
        raise DataError("The cutscene cannot be read")
    return scene


def _camera(source: _Reader) -> CameraKey:
    time, x, y, zoom, way = source.take(_CAMERA)
    return CameraKey(time, x, y, zoom, Way(way))


def _actor(source: _Reader) -> Actor:
    kind, colours, until, on_ground, shadow, name, keys = source.take(_ACTOR)
    text = source.bytes(name).decode("utf-8", "replace")
    if not keys:
        raise DataError("An object of the cutscene is nowhere")
    found = []
    for _ in range(keys):
        time, x, y, way, turn = source.take(_KEY)
        found.append(Key(time, x, y, Way(way), Turn(turn)))
    return Actor(kind, colours, tuple(found), until, bool(on_ground), shadow, text)


def _effect(source: _Reader) -> Effect:
    kind, start, length = source.take(_EFFECT)
    return Effect(Kind(kind), start, length, tuple(source.bytes(VALUES.get(Kind(kind), 0))))
