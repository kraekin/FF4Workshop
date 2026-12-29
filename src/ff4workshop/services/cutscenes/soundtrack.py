"""The music and sounds of a cutscene, to be played with its preview."""

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import SCREENS, Cutscene, Kind
from ff4workshop.project.session import Session
from ff4workshop.services.sound.memory import song_memory
from ff4workshop.services.sound.player import Cue, Track
from ff4workshop.services.sound.sequencer import RATE, STEP, Fade

_STEPS = RATE / STEP / SCREENS
"""Steps of the sound program in one screen."""


def step_of(time: float) -> int:
    return round(time * _STEPS)


def time_of(step: int) -> float:
    return step / _STEPS


def soundtrack(session: Session, scene: Cutscene, start: int) -> Track | None:
    """Everything that is heard from a time on, or nothing if that is nothing."""
    cues = []
    for effect in sorted(scene.effects, key=lambda one: one.start):
        step = step_of(effect.start)
        if effect.kind is Kind.SONG:
            try:
                cues.append(Cue(step, memory=song_memory(session, effect.values[0])))
            except DataError:
                continue  # The music window says what is wrong with it.
        elif effect.kind is Kind.SOUND and effect.start >= start:
            cues.append(Cue(step, effect=effect.values[0]))
        elif effect.kind is Kind.FADE_SONG:
            cues.append(Cue(step, fade=Fade.OUT))
        elif effect.kind is Kind.VOLUME:
            cues.append(Cue(step, fade=Fade.UP if effect.values[0] else Fade.HALF))
    if not cues:
        return None
    memory = song_memory(session, None)
    return Track(memory, start=step_of(start), cues=tuple(cues), end=step_of(scene.length))
