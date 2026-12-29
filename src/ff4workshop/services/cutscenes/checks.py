"""What is wrong with a cutscene, in plain words, and when."""

from dataclasses import dataclass
from functools import lru_cache

from ff4workshop.model.cutscene import SCREENS, Cutscene, Kind
from ff4workshop.model.scripts import ENDLESS_SOUNDS
from ff4workshop.services.cutscenes.compiling import FASTEST_CAMERA, MOST_OBJECTS, camera_step
from ff4workshop.services.cutscenes.kinds import BIG
from ff4workshop.services.cutscenes.motion import camera_at, explosions_at
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.cutscenes.rows import FREE_ROWS, used_colours

_STEP = 10
"""Looking at every screen would take too long."""
_LINE_PARTS, _LINE_PIECES = 32, 34
"""The console draws so many parts of objects next to each other, and so many pieces of 8 pixels."""
_PARTS, _KEPT = 128, 32
"""How many parts there can be at all, and how many are kept for explosions."""
_MANY = 20


@dataclass(frozen=True, slots=True)
class Problem:
    text: str
    time: int | None = None
    stops: bool = False
    """The game cannot play it like this, so the ROM cannot be exported."""


def problems(pictures: CutscenePictures, scene: Cutscene) -> tuple[Problem, ...]:
    found = list(_blocking(scene))
    if not any(problem.stops for problem in found):
        found += [*_never_stopped(scene), *_crowded(pictures, scene)]
    return tuple(found)


def _blocking(scene: Cutscene) -> list[Problem]:
    found = []
    if (time := _too_fast(scene)) is not None:
        found.append(Problem(
            "The camera moves too fast here. Give it more time, or a shorter way.", time, True
        ))  # fmt: skip
    shadows = sum(bool(actor.shadow) for actor in scene.actors)
    if (count := len(scene.actors) + shadows) > MOST_OBJECTS:
        found.append(Problem(
            f"There is room for {MOST_OBJECTS} objects and shadows, and these are {count}.",
            stops=True,
        ))  # fmt: skip
    if (count := len(used_colours(scene))) > FREE_ROWS:
        found.append(Problem(
            f"There are {count} sets of colours besides those of the vehicles. There is room for "
            f"{FREE_ROWS} in one cutscene.", stops=True,
        ))  # fmt: skip
    return found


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


def _too_fast(scene: Cutscene) -> int | None:
    return _first_too_fast(scene.camera, scene.length)


@lru_cache(16)
def _first_too_fast(camera: tuple, length: int) -> int | None:
    scene = Cutscene(length, camera)
    before = camera_at(scene, 0)
    for time in range(1, length):
        now = camera_at(scene, time)
        if camera_step(before, now) > FASTEST_CAMERA:
            return time
        before = now
    return None


def _crowded(pictures: CutscenePictures, scene: Cutscene) -> list[Problem]:
    """Moments with more than the console can show, or with so much that the game is slowed."""
    for time in range(0, scene.length, _STEP):
        parts = list(pictures.parts(scene, time))
        room = _PARTS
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


def when(problem: Problem) -> str:
    return (
        problem.text if problem.time is None else f"{problem.time / SCREENS:.1f} s: {problem.text}"
    )
