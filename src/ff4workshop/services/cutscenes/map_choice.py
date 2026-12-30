"""Choosing a place on a world map, such as where a ship is parked or where the camera looks."""

from collections.abc import Callable
from dataclasses import dataclass

from ff4workshop.model.maps import FIRST_WORLD_MAP
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import open_scene
from ff4workshop.services.world_scene import WorldScene


@dataclass(frozen=True)
class MapChoice:
    maps: Maps
    pictures: CutscenePictures
    what: str
    """What is there, such as "The ship"."""
    world: int
    x: int
    y: int
    """In tiles."""
    put: Callable[[int, int, int], None]
    """Takes over another place: x, y and the world."""
    worlds: tuple[tuple[int, str], ...] = ()
    """The worlds that it can be on, with their names, if there is a choice."""

    def scene(self, world: int) -> WorldScene:
        return open_scene(self.maps, self.maps.get(FIRST_WORLD_MAP + world))
