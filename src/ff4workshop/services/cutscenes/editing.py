"""Changes to a cutscene. Each function returns a new one, so any of them can be undone."""

from dataclasses import dataclass, replace

from ff4workshop.model.cutscene import (
    BLUE,
    GREEN,
    LONGEST,
    SPIRAL,
    WHOLE,
    Actor,
    Angle,
    CameraKey,
    Cutscene,
    Effect,
    Key,
    Kind,
    Way,
)
from ff4workshop.services.cutscenes.kinds import EXPLOSION, object_kinds
from ff4workshop.services.cutscenes.motion import (
    CameraView,
    camera_at,
    own_place,
    to_map,
    to_screen,
)
from ff4workshop.services.cutscenes.room_editing import put_party
from ff4workshop.services.cutscenes.zoom import MIDDLE_X, MIDDLE_Y, SPRITE_SIZE, Zoom, most_zoom

SCENE, CAMERA, ACTOR, EFFECT = "scene", "camera", "actor", "effect"
FADES = (Kind.FADE_IN, Kind.FADE_OUT)
MOMENTS = (
    Kind.SOUND, Kind.SONG, Kind.FADE_SONG, Kind.VOLUME, Kind.TILES, Kind.PARK, Kind.SWITCH,
    Kind.BUTTON,
)  # fmt: skip
"""Effects without a length."""
FULL_SCREEN = 256, 224
_HALF = SPRITE_SIZE // 2
_LENGTHS = {
    Kind.FADE_IN: 30, Kind.FADE_OUT: 30, Kind.SHAKE: 60, Kind.EXPLOSIONS: 120, Kind.TINT: 60,
    Kind.QUAKE: 60, Kind.LIGHTS: 180, Kind.LAYER: 60,
}  # fmt: skip
_SPARKLE = 21
_VALUES = {
    Kind.EXPLOSIONS: (120, 112, 4, 1, 1, 0, 0), Kind.SOUND: (1,), Kind.SONG: (1,),
    Kind.TINT: (BLUE | GREEN, 0, 16, 0),
    Kind.LIGHTS: (SPIRAL, 112, 104, _SPARKLE, EXPLOSION, 8, 0, 80, 2),
    Kind.PARK: (1, 1, 102, 158, 0, 0), Kind.SWITCH: (0, 1), Kind.QUAKE: (0,),
    Kind.VOLUME: (0,), Kind.LAYER: (0, 0, 0, 64, 0),
}  # fmt: skip
_NEXT_TO = 24
"""How far from the first object a copy of it is."""


@dataclass(frozen=True, slots=True)
class Choice:
    """What is chosen in the window: the cutscene itself, its camera, an object or an effect."""

    what: str = SCENE
    index: int = 0


def chosen_exists(scene: Cutscene, choice: Choice) -> bool:
    many = {ACTOR: len(scene.actors), EFFECT: len(scene.effects)}
    return choice.index < many.get(choice.what, 1)


# Lists of things


def _with(items: tuple, index: int, item: object) -> tuple:
    return (*items[:index], item, *items[index + 1 :])


def with_actor(scene: Cutscene, index: int, actor: Actor) -> Cutscene:
    return replace(scene, actors=_with(scene.actors, index, actor))


def with_effect(scene: Cutscene, index: int, effect: Effect) -> Cutscene:
    return replace(scene, effects=_with(scene.effects, index, effect))


def remove(scene: Cutscene, choice: Choice) -> Cutscene:
    at = choice.index
    if choice.what == ACTOR:
        return replace(scene, actors=scene.actors[:at] + scene.actors[at + 1 :])
    if choice.what == EFFECT:
        return replace(scene, effects=scene.effects[:at] + scene.effects[at + 1 :])
    return scene


def reorder(scene: Cutscene, index: int, new: int) -> Cutscene:
    """Put an object in front of others, or behind them. The first one is in front."""
    others = [*scene.actors[:index], *scene.actors[index + 1 :]]
    others.insert(new, scene.actors[index])
    return replace(scene, actors=tuple(others))


# The points of a path


def keys_of(scene: Cutscene, choice: Choice) -> tuple[Key, ...] | tuple[CameraKey, ...]:
    if choice.what == CAMERA:
        return scene.camera
    return scene.actors[choice.index].keys if choice.what == ACTOR else ()


def _with_keys(scene: Cutscene, choice: Choice, keys: tuple) -> Cutscene:
    if choice.what == CAMERA:
        return replace(scene, camera=keys)
    return with_actor(scene, choice.index, replace(scene.actors[choice.index], keys=keys))


def key_at(scene: Cutscene, choice: Choice, time: int) -> int | None:
    """The point at exactly this time."""
    return next((i for i, key in enumerate(keys_of(scene, choice)) if key.time == time), None)


def key_before(scene: Cutscene, choice: Choice, time: int) -> int:
    """The point that decides what happens at a time."""
    keys = keys_of(scene, choice)
    return max((i for i, key in enumerate(keys) if key.time <= time), default=0)


def change_key(scene: Cutscene, choice: Choice, index: int, **values) -> Cutscene:
    keys = keys_of(scene, choice)
    return _with_keys(scene, choice, _with(keys, index, replace(keys[index], **values)))


def remove_key(scene: Cutscene, choice: Choice, index: int) -> Cutscene:
    """The last point stays, because an object has to be somewhere."""
    keys = keys_of(scene, choice)
    if len(keys) < 2:
        return scene
    rest = keys[:index] + keys[index + 1 :]
    if choice.what == CAMERA and index == 0:
        rest = (replace(rest[0], time=0), *rest[1:])
    return _with_keys(scene, choice, rest)


def move_key(scene: Cutscene, choice: Choice, index: int, time: int) -> Cutscene:
    """Change when a point is reached. It stays between the ones beside it."""
    keys = keys_of(scene, choice)
    if choice.what == CAMERA and index == 0:
        return scene
    least = keys[index - 1].time + 1 if index else 0
    most = scene.length - 1
    if index + 1 < len(keys):
        most = keys[index + 1].time - 1
    elif choice.what == ACTOR and scene.actors[choice.index].until != WHOLE:
        most = min(most, scene.actors[choice.index].until - 1)
    time = max(least, min(time, max(most, least)))
    return change_key(scene, choice, index, time=time)


def add_key(scene: Cutscene, choice: Choice, time: int) -> Cutscene:
    """A point where the thing is at this time anyway."""
    if key_at(scene, choice, time) is not None:
        return scene
    if choice.what == CAMERA:
        view = camera_at(scene, time)
        return put_camera(scene, time, view.x, view.y, view.zoom)
    x, y = own_place(scene.actors[choice.index], time)
    return put_actor(scene, choice.index, time, x, y)


# Objects


def put_actor(scene: Cutscene, index: int, time: int, x: int, y: int) -> Cutscene:
    """Be at a place at a time. The other points stay."""
    actor = scene.actors[index]
    before = actor.keys[key_before(scene, Choice(ACTOR, index), time)]
    return with_actor(scene, index, actor.with_key(replace(before, time=time, x=x, y=y)))


def drag_actor(
    zoom: Zoom, scene: Cutscene, index: int, time: int, right: int, down: int
) -> Cutscene:
    """Move an object by so many pixels of the screen."""
    actor = scene.actors[index]
    x, y = own_place(actor, time)
    if not actor.on_ground:
        return put_actor(scene, index, time, x + right, y + down)
    camera = camera_at(scene, time)
    across, line = to_screen(zoom, scene, camera, x, y)
    # The way back is rounded. This leaves what does not move exactly where it is.
    a = to_map(zoom, scene, camera, across, line)
    b = to_map(zoom, scene, camera, across + right, line + down)
    return put_actor(scene, index, time, x + b[0] - a[0], y + b[1] - a[1])


def shift_actor(scene: Cutscene, index: int, start: int) -> Cutscene:
    """Begin at another time, with everything that the object does."""
    actor = scene.actors[index]
    by = max(0, min(start, scene.length - 1)) - actor.start
    by = min(by, LONGEST - actor.keys[-1].time)
    keys = tuple(replace(key, time=key.time + by) for key in actor.keys)
    until = actor.until if actor.until == WHOLE else min(actor.until + by, LONGEST)
    return with_actor(scene, index, replace(actor, keys=keys, until=until))


def set_until(scene: Cutscene, index: int, until: int) -> Cutscene:
    """Disappear at a time, or never if that is at the end."""
    actor = scene.actors[index]
    until = WHOLE if until >= scene.length else max(until, actor.start + 1)
    # Points that would never be reached would only be in the way.
    keys = tuple(key for key in actor.keys if key.time < until)
    return with_actor(scene, index, replace(actor, until=until, keys=keys))


def set_on_ground(zoom: Zoom, scene: Cutscene, index: int, on: bool) -> Cutscene:
    """Move with the map or with the screen. At every point, the object is where it was."""
    actor = scene.actors[index]
    if actor.on_ground == on:
        return scene
    change = to_map if on else to_screen
    keys = []
    for key in actor.keys:
        x, y = change(zoom, scene, camera_at(scene, key.time), key.x, key.y)
        keys.append(replace(key, x=x, y=y))
    return with_actor(scene, index, replace(actor, on_ground=on, keys=tuple(keys)))


def set_kind(scene: Cutscene, index: int, number: int) -> Cutscene:
    """Another object that does the same. It also gets its own colours."""
    actor, kind = scene.actors[index], object_kinds()[number]
    return with_actor(scene, index, replace(actor, kind=number, colours=kind.colours))


def add_actor(zoom: Zoom, scene: Cutscene, number: int, time: int) -> Cutscene:
    """A new object in the middle of the screen, which is there from this time on."""
    kind = object_kinds()[number]
    left, top, right, bottom = kind.pictures[0].box
    shift = len(scene.actors) % 5 * 8
    x, y = MIDDLE_X + _HALF - (left + right) // 2, MIDDLE_Y - (top + bottom) // 2
    x, y = x + shift, y + shift
    on_ground = not kind.flies
    if on_ground:
        x, y = to_map(zoom, scene, camera_at(scene, time), x, y)
    # What belongs to an explosion or to the ground is behind what flies.
    actor = Actor(number, kind.colours, (Key(time, x, y),), on_ground=on_ground)
    return replace(scene, actors=(*scene.actors, actor))


def copy_actor(scene: Cutscene, index: int) -> Cutscene:
    """The same object again next to it, with the same path."""
    actor = scene.actors[index]
    keys = tuple(replace(key, x=key.x + _NEXT_TO, y=key.y + _HALF) for key in actor.keys)
    new = replace(actor, keys=keys)
    actors = (*scene.actors[: index + 1], new, *scene.actors[index + 1 :])
    return replace(scene, actors=actors)


# The camera


def put_camera(scene: Cutscene, time: int, x: int, y: int, zoom: int | None = None) -> Cutscene:
    before = scene.camera[key_before(scene, Choice(CAMERA), time)]
    zoom = camera_at(scene, time).zoom if zoom is None else zoom
    key = replace(before, time=time, x=x, y=y, zoom=max(0, min(zoom, most_zoom(scene.angle))))
    keys = [one for one in scene.camera if one.time != time]
    return replace(scene, camera=tuple(sorted([*keys, key], key=lambda one: one.time)))


def drag_camera(zoom: Zoom, scene: Cutscene, time: int, place: tuple, to: tuple) -> Cutscene:
    """Pull the map along with the mouse, from one place of the screen to another."""
    if scene.is_room:
        key = scene.camera[0]
        return put_party(scene, x=key.x + place[0] - to[0], y=key.y + place[1] - to[1])
    camera: CameraView = camera_at(scene, time)
    a, b = to_map(zoom, scene, camera, *place), to_map(zoom, scene, camera, *to)
    return put_camera(scene, time, camera.x + a[0] - b[0], camera.y + a[1] - b[1])


def set_angle(scene: Cutscene, angle: Angle) -> Cutscene:
    """Not all views count the zoom the same, so it changes with them."""
    before, most = most_zoom(scene.angle), most_zoom(angle)
    keys = tuple(replace(key, zoom=key.zoom * most // before) for key in scene.camera)
    return replace(scene, angle=angle, camera=keys)


# Effects


def add_effect(
    scene: Cutscene, kind: Kind, time: int, values: tuple[int, ...] | None = None
) -> Cutscene:
    values = _VALUES.get(kind, ()) if values is None else values
    length = min(_LENGTHS.get(kind, 0), scene.length - time)
    if kind is Kind.FADE_OUT and time + _LENGTHS[kind] > scene.length:
        # One wants the fade at the end, not one that is cut short.
        time, length = max(0, scene.length - _LENGTHS[kind]), min(_LENGTHS[kind], scene.length)
    return replace(scene, effects=(*scene.effects, Effect(kind, time, length, values)))


def move_effect(scene: Cutscene, index: int, start: int) -> Cutscene:
    effect = scene.effects[index]
    most = max(scene.length - max(effect.length, 1), 0)
    return with_effect(scene, index, replace(effect, start=max(0, min(start, most))))


def resize_effect(scene: Cutscene, index: int, end: int) -> Cutscene:
    effect = scene.effects[index]
    least = 0 if effect.kind in (*FADES, Kind.FLASH, Kind.LAYER) else 1
    length = max(least, min(end, scene.length) - effect.start)
    return with_effect(scene, index, replace(effect, length=length))


def set_value(scene: Cutscene, index: int, place: int, value: int) -> Cutscene:
    effect = scene.effects[index]
    return with_effect(scene, index, replace(effect, values=_with(effect.values, place, value)))


# The whole


def set_length(scene: Cutscene, length: int) -> Cutscene:
    """What ended with the cutscene still does."""
    length = max(1, min(length, LONGEST))
    effects = []
    for effect in scene.effects:
        if effect.end == scene.length and effect.length:
            by = length - scene.length
            if effect.kind is Kind.FADE_OUT:
                effect = replace(effect, start=max(0, effect.start + by))
            else:
                effect = replace(effect, length=max(1, effect.length + by))
        effects.append(effect)
    return replace(scene, length=length, effects=tuple(effects))


def new_cutscene(x: int, y: int, world: int = 0) -> Cutscene:
    """Five seconds over a place of a world map, with a fade at both ends."""
    length = 300
    return Cutscene(
        length,
        (CameraKey(0, x, y, 0, Way.STEADY),),
        world,
        effects=(Effect(Kind.FADE_IN, 0, 30), Effect(Kind.FADE_OUT, length - 30, 30)),
    )
