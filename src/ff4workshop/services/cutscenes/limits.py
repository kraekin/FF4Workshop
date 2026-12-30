"""What the game cannot play. Such a cutscene cannot be exported, and the window says why."""

from dataclasses import dataclass
from functools import lru_cache

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import SCREENS, Cutscene, Effect, Kind
from ff4workshop.services.cutscenes.kinds import object_kinds
from ff4workshop.services.cutscenes.lights import lights
from ff4workshop.services.cutscenes.motion import CameraView, camera_at, of_kind
from ff4workshop.services.cutscenes.rows import free_rows, used_colours

FASTEST_CAMERA = 8
"""The game can load one line of the map for each screen, and needs two for a corner."""
MOST_OBJECTS = 32
"""Shadows and lights count as well."""
MOST_CIRCLES = 4
"""The game can move so many groups of lights at once."""


@dataclass(frozen=True, slots=True)
class Problem:
    text: str
    time: int | None = None
    stops: bool = False
    """The game cannot play it like this, so the ROM cannot be exported."""


def check_playable(scene: Cutscene) -> None:
    """Raise a DataError if the game cannot play it."""
    for problem in blocking(scene):
        raise DataError(when(problem).rstrip("."))


def when(problem: Problem) -> str:
    return (
        problem.text if problem.time is None else f"{problem.time / SCREENS:.1f} s: {problem.text}"
    )


def blocking(scene: Cutscene) -> list[Problem]:
    found = []
    if missing := _not_in_rooms(scene):
        found.append(Problem(
            f"The game has the pictures of these only on the worlds: {missing}.", stops=True
        ))  # fmt: skip
    if (time := _too_fast(scene)) is not None:
        found.append(Problem(
            "The camera moves too fast here. Give it more time, or a shorter way.", time, True
        ))  # fmt: skip
    if (count := objects_needed(scene)) > MOST_OBJECTS:
        found.append(Problem(
            f"There is room for {MOST_OBJECTS} objects, shadows and lights, and these are {count}.",
            stops=True,
        ))  # fmt: skip
    if late := [effect.start for effect, group in circle_groups(scene) if group is None]:
        found.append(Problem(
            f"Only {MOST_CIRCLES} effects with circling objects can play at the same time.",
            late[0], True,
        ))  # fmt: skip
    if (count := len(used_colours(scene))) > (room := free_rows(scene)):
        others = "that this map has" if scene.is_room else "of the vehicles"
        found.append(Problem(
            f"There are {count} sets of colours besides those {others}. There is room for {room} "
            "in one cutscene.", stops=True,
        ))  # fmt: skip
    return found


def objects_needed(scene: Cutscene) -> int:
    shadows = sum(bool(actor.shadow) for actor in scene.actors)
    return len(scene.actors) + shadows + sum(1 for _ in lights(scene))


def circle_groups(scene: Cutscene) -> list[tuple[Effect, int | None]]:
    """Which group of lights each effect uses, or None if all of them are in use."""
    until, result = [0] * MOST_CIRCLES, []
    for effect in of_kind(scene, Kind.LIGHTS):
        group = next((i for i, end in enumerate(until) if end <= effect.start), None)
        if group is not None:
            until[group] = effect.end
        result.append((effect, group))
    return result


def camera_step(before: CameraView, now: CameraView) -> int:
    """How far the camera moves in one screen, in pixels."""
    return max(abs(now.x - before.x), abs(now.y - before.y))


def _not_in_rooms(scene: Cutscene) -> str:
    """The objects that a map with rooms cannot show."""
    if not scene.is_room:
        return ""
    kinds = object_kinds()
    used = [actor.kind for actor in scene.actors]
    used += [effect.values[3] for effect in of_kind(scene, Kind.LIGHTS)]
    names = [kinds[one].name for one in used if one in kinds and not kinds[one].in_rooms]
    if any(actor.shadow for actor in scene.actors):
        names.append("shadows")
    return ", ".join(dict.fromkeys(names))


def _too_fast(scene: Cutscene) -> int | None:
    return None if scene.is_room else _first_too_fast(scene.camera, scene.length)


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
