"""What is wrong with a cutscene, in plain words, and when."""

from ff4workshop.model.cutscene import Cutscene, Kind
from ff4workshop.model.scripts import ENDLESS_SOUNDS
from ff4workshop.services.cutscenes.kinds import BIG
from ff4workshop.services.cutscenes.limits import Problem, blocking
from ff4workshop.services.cutscenes.motion import explosions_at
from ff4workshop.services.cutscenes.picture import CutscenePictures

_STEP = 10
"""Looking at every screen would take too long."""
_LINE_PARTS, _LINE_PIECES = 32, 34
"""The console draws so many parts of objects next to each other, and so many pieces of 8 pixels."""
_PARTS, _ROOM_PARTS, _KEPT = 128, 64, 32
"""How many parts there can be at all, how many on a map with characters, and how many are kept for
explosions."""
_MANY = 20


def problems(pictures: CutscenePictures, scene: Cutscene) -> tuple[Problem, ...]:
    found = blocking(scene)
    if not any(problem.stops for problem in found):
        found += [*_never_stopped(scene), *_crowded(pictures, scene)]
    return tuple(found)


def _never_stopped(scene: Cutscene) -> list[Problem]:
    """A sound that goes on by itself, until other music plays."""
    sounds = [one for one in scene.effects if one.kind in (Kind.SOUND, Kind.SONG)]
    last = max(sounds, key=lambda one: one.start, default=None)
    goes_on = last and last.kind is Kind.SOUND and last.values[0] in ENDLESS_SOUNDS
    if not goes_on or (scene.map_song and not scene.stays_dark):
        return []
    return [Problem(
        "This sound goes on after the cutscene. Stop it with sound 0.", last.start
    )]  # fmt: skip


def _crowded(pictures: CutscenePictures, scene: Cutscene) -> list[Problem]:
    """Moments with more than the console can show, or with so much that the game is slowed."""
    for time in range(0, scene.length, _STEP):
        parts = list(pictures.parts(scene, time))
        room = _ROOM_PARTS if scene.is_room else _PARTS
        if effect := explosions_at(scene, time):
            # They are in the places that are kept for them.
            room -= _KEPT
            parts = parts[4 * effect.values[2] :] if len(parts) > room else parts
        lines, pieces = [0] * 256, [0] * 256
        for part in parts:
            size = 16 if part.look & BIG else 8
            for line in range(max(part.y, 0), min(part.y + size, 256)):
                lines[line] += 1
                pieces[line] += size // 8
        if len(parts) > room or max(lines) > _LINE_PARTS or max(pieces) > _LINE_PIECES:
            return [Problem(
                "There is more next to each other here than the console can show, so parts of "
                "some objects will be missing.", time,
            )]  # fmt: skip
    for time in range(0, scene.length, _STEP):
        there = sum(actor.start <= time < actor.until for actor in scene.actors)
        if there > _MANY:
            return [Problem(
                f"More than {_MANY} objects at once can make the game slower here.", time
            )]  # fmt: skip
    return []
