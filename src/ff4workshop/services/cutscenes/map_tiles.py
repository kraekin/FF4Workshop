"""The tiles that a cutscene can put on its map."""

from collections.abc import Callable
from dataclasses import dataclass

from ff4workshop.errors import DataError
from ff4workshop.services.cutscenes.motion import CameraView
from ff4workshop.services.scene import Scene
from ff4workshop.services.world_scene import WorldScene

_TILE = 16
_MOST = 24
"""How many tiles one effect can change. The game has little time to change them."""


@dataclass(frozen=True)
class MapTiles:
    scene: Scene | WorldScene
    """To draw them."""
    corners: Callable[[int], tuple[int, ...]]
    """The four pieces of a tile, as the game has them in memory."""
    last: int
    """The last place on the map, across and down."""

    def at_camera(self, camera: CameraView) -> tuple[int, ...]:
        """The values of a new effect: the tile in the middle of the screen, as it is."""
        x, y = (max(0, min(place // _TILE, self.last)) for place in (camera.x, camera.y))
        game_map = self.scene.map
        tile = game_map.layer1[y * game_map.grid.width + x]
        return x, y, 1, 1, *self.pieces(1, 1, bytes((tile,)))

    def pieces(self, across: int, down: int, tiles: bytes) -> tuple[int, ...]:
        """All pieces of some tiles, row by row."""
        if across * down > _MOST:
            raise DataError(f"One effect can change up to {_MOST} tiles. Use another one as well")
        result: list[int] = []
        for row in range(down):
            corners = [self.corners(tile) for tile in tiles[row * across : (row + 1) * across]]
            for half in (0, 2):
                result += [piece for one in corners for piece in one[half : half + 2]]
        return tuple(result)
