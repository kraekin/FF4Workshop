"""A world map so small that all of it can be seen, to choose where the camera is."""

from collections import Counter

from ff4workshop.model.cutscene import Cutscene
from ff4workshop.services.cutscenes.motion import CameraView, camera_at, to_map
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.cutscenes.zoom import LINES, Zoom

TILE = 16


def world_size(pictures: CutscenePictures, world: int) -> int:
    """The width and height of a world map in tiles."""
    return pictures.world(world).width


def small_world(pictures: CutscenePictures, world: int) -> tuple[int, bytes]:
    """The width in tiles, and three bytes of colour for each tile."""
    found = pictures.world(world)
    colours, tileset = found.tileset.colours(0), found.tileset
    middle = []
    for rows in tileset.behind:
        counts = Counter(value for row in rows for value in row)
        total = [
            sum(colours[value][part] * count for value, count in counts.items()) // (TILE * TILE)
            for part in range(3)
        ]
        middle.append(bytes(total))
    return found.width, b"".join(middle[tile] for tile in found.tiles)


def seen(zoom: Zoom, scene: Cutscene, time: int) -> list[tuple[float, float]]:
    """The corners of what the camera sees, in tiles. It is wider at the top, as from above."""
    camera = camera_at(scene, time)
    corners = ((0, 0), (255, 0), (255, LINES - 1), (0, LINES - 1))
    return [
        (x / TILE, y / TILE)
        for x, y in (_corner(zoom, scene, camera, *corner) for corner in corners)
    ]


def _corner(zoom: Zoom, scene: Cutscene, camera: CameraView, x: int, y: int) -> tuple[int, int]:
    # These places are of things of 16 pixels, and the corner is a point.
    across, down = to_map(zoom, scene, camera, x - TILE // 2, y - TILE // 2)
    return across + TILE // 2, down + TILE // 2


def middle_of(scene: Cutscene, time: int) -> tuple[float, float]:
    camera = camera_at(scene, time)
    return camera.x / TILE + 0.5, camera.y / TILE + 0.5
