"""The sounds of a battle animation, to be played with its preview."""

from collections.abc import Sequence

from ff4workshop.project.session import Session
from ff4workshop.services.animations.screen import Shot
from ff4workshop.services.cutscenes.soundtrack import step_of, time_of
from ff4workshop.services.sound.memory import song_memory
from ff4workshop.services.sound.player import Cue, Track

_REST = 150
"""Screens for the last sound to end in."""


def sounds_of(session: Session, shots: Sequence[Shot], start: int, speed: float) -> Track | None:
    """Everything that is heard from a screen on. Slower pictures have their sounds later."""
    cues = tuple(
        Cue(step_of(at / speed), effect=number, pan=pan)
        for at, shot in enumerate(shots) if at >= start for number, pan in shot.sounds
    )  # fmt: skip
    if not cues:
        return None
    end = step_of(len(shots) / speed + _REST)
    return Track(song_memory(session, None), start=step_of(start / speed), cues=cues, end=end)


def heard_screen(step: int, speed: float) -> float:
    """The screen that belongs to a step of the sound program."""
    return time_of(step) * speed
