"""The rows of the timeline: which bars and points each of them has."""

from dataclasses import dataclass

from ff4workshop.model.cutscene import WHOLE, Cutscene, Effect, Kind
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, MOMENTS, Choice
from ff4workshop.services.cutscenes.sections import EFFECT_NAMES, actor_name
from ff4workshop.services.labels import Labels
from ff4workshop.services.sound.names import sound_name

_ROWS = (
    ("Light", (Kind.FADE_IN, Kind.FADE_OUT, Kind.FLASH)),
    ("Shaking", (Kind.SHAKE,)),
    ("Explosions", (Kind.EXPLOSIONS,)),
    ("Sounds", (Kind.SOUND,)),
    ("Music", (Kind.SONG, Kind.FADE_SONG)),
)


@dataclass(frozen=True, slots=True)
class Bar:
    choice: Choice
    start: int
    end: int
    text: str = ""
    keys: tuple[int, ...] = ()
    """The times of points on it."""
    is_moment: bool = False
    """It has no length, so its end cannot be pulled."""
    may_shift: bool = True


@dataclass(frozen=True, slots=True)
class Row:
    name: str
    bars: tuple[Bar, ...]
    choice: Choice | None = None
    """What a click on the name chooses."""


def rows(scene: Cutscene, labels: Labels) -> list[Row]:
    camera = Choice(CAMERA)
    keys = tuple(key.time for key in scene.camera)
    result = [Row("Camera", (Bar(camera, 0, scene.length, keys=keys, may_shift=False),), camera)]
    for name, kinds in _ROWS:
        bars = tuple(
            Bar(Choice(EFFECT, i), one.start, max(one.end, one.start + 1), _text(one, labels),
                is_moment=one.kind in MOMENTS)
            for i, one in enumerate(scene.effects) if one.kind in kinds
        )  # fmt: skip
        result.append(Row(name, bars, bars[0].choice if bars else None))
    for i, actor in enumerate(scene.actors):
        choice = Choice(ACTOR, i)
        end = scene.length if actor.until == WHOLE else actor.until
        bar = Bar(choice, actor.start, end, keys=tuple(key.time for key in actor.keys))
        result.append(Row(actor_name(scene, i), (bar,), choice))
    return result


def _text(effect: Effect, labels: Labels) -> str:
    if effect.kind is Kind.SOUND:
        return sound_name(labels, effect.values[0])
    if effect.kind is Kind.SONG:
        return labels.song(effect.values[0])
    return "Fade out" if effect.kind is Kind.FADE_SONG else EFFECT_NAMES[effect.kind]
