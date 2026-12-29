"""Which map a cutscene is on."""

from dataclasses import replace

from ff4workshop.model.cutscene import ROOM, Angle, CameraKey, Cutscene, End, Kind, Start

TILE = 16
LAST_TILE = 31
_BARON = 102 * TILE, 158 * TILE
"""Where a cutscene is that comes from another kind of map: above the Kingdom of Baron."""
_ROOM_MIDDLE = 16 * TILE, 16 * TILE


def set_world(scene: Cutscene, world: int) -> Cutscene:
    """Another world, or a map with rooms. The two have different places, so the camera begins
    again, and so do changes of the map."""
    if world == scene.world:
        return scene
    if ROOM not in (world, scene.world):
        return replace(scene, world=world)
    effects = tuple(one for one in scene.effects if one.kind not in (Kind.TILES, Kind.LAYER))
    if world == ROOM:
        actors = tuple(replace(one, on_ground=False) for one in scene.actors)
        return replace(
            scene, world=world, camera=(CameraKey(0, *_ROOM_MIDDLE),), angle=Angle.AIRSHIP,
            vehicles=False, start=Start.HERE, end=End.STAY, effects=effects, actors=actors,
        )  # fmt: skip
    return replace(
        scene, world=world, camera=(CameraKey(0, *_BARON),), start=Start.FADE, end=End.BACK,
        effects=effects, room=0,
    )  # fmt: skip


def put_party(scene: Cutscene, **place: int) -> Cutscene:
    """Show another part of a map with rooms, in whole tiles."""
    first = scene.camera[0]
    most = LAST_TILE * TILE
    x, y = (
        max(0, min((value + TILE // 2) // TILE * TILE, most))
        for value in (place.get("x", first.x), place.get("y", first.y))
    )
    return replace(scene, camera=(replace(first, x=x, y=y),))
