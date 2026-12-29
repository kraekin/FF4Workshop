"""The music and sounds of a cutscene, to be played with its preview."""

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import SCREENS, Cutscene, Kind
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.film import Film
from ff4workshop.services.sound.memory import song_memory
from ff4workshop.services.sound.player import Cue, Track
from ff4workshop.services.sound.sequencer import RATE, STEP, Fade

_SONGS, _SOUND = (1, 3, 4), 2
"""Orders for the sound program. Others are for menus."""
_FADES = {0x85: Fade.OUT, 0x87: Fade.HALF, 0x89: Fade.UP}
_STEPS = RATE / STEP / SCREENS
"""Steps of the sound program in one screen."""


def step_of(time: float) -> int:
    return round(time * _STEPS)


def time_of(step: int) -> float:
    return step / _STEPS


def film_track(session: Session, film: Film, start: int, song: int | None) -> Track | None:
    """The same for a cutscene that is a program. A song may play already when it begins."""
    cues = [] if song is None else [_song(session, 0, song)]
    for heard in film.sounds:
        step, (order, number, *_) = step_of(heard.screen), heard.order
        if order in _SONGS:
            cues.append(_song(session, step, number))
        elif order == _SOUND and heard.screen >= start:
            cues.append(Cue(step, effect=number))
        elif order in _FADES:
            cues.append(Cue(step, fade=_FADES[order]))
    return _track(session, [cue for cue in cues if cue], start, film.length)


def _song(session: Session, step: int, number: int) -> Cue | None:
    try:
        return Cue(step, memory=song_memory(session, number))
    except DataError:
        return None  # The music window says what is wrong with it.


def _track(session: Session, cues: list[Cue], start: int, length: int) -> Track | None:
    if not cues:
        return None
    memory = song_memory(session, None)
    return Track(memory, start=step_of(start), cues=tuple(cues), end=step_of(length))


def soundtrack(session: Session, scene: Cutscene, start: int) -> Track | None:
    """Everything that is heard from a time on, or nothing if that is nothing."""
    cues = []
    for effect in sorted(scene.effects, key=lambda one: one.start):
        step = step_of(effect.start)
        if effect.kind is Kind.SONG:
            if cue := _song(session, step, effect.values[0]):
                cues.append(cue)
        elif effect.kind is Kind.SOUND and effect.start >= start:
            cues.append(Cue(step, effect=effect.values[0]))
        elif effect.kind is Kind.FADE_SONG:
            cues.append(Cue(step, fade=Fade.OUT))
        elif effect.kind is Kind.VOLUME:
            cues.append(Cue(step, fade=Fade.UP if effect.values[0] else Fade.HALF))
    return _track(session, cues, start, scene.length)
