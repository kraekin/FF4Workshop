"""Taking tiles off a map and putting them down somewhere else."""

from collections import Counter
from dataclasses import dataclass, field

from ff4workshop.model.maps import GameMap, Grid
from ff4workshop.services import painting
from ff4workshop.services.map_areas import Area, tile_around
from ff4workshop.services.painting import LAYER1, Layers, Pattern

_MOST_KEPT = 50


@dataclass
class Carried:
    """Tiles that were taken off a map. What is under them comes back when they move on."""

    pattern: Pattern
    active: int
    """The layer they came from, if the pattern does not say it."""
    under: Layers
    """The map without them."""
    shown: Layers
    area: Area
    """The map as it was when they were put down last, and where that was."""
    trail: list[tuple[Layers, Area]] = field(default_factory=list)
    """Earlier places, for undo."""

    def at(self, x: int, y: int, grid: Grid) -> tuple[Layers, Area]:
        """The map with the tiles in another place."""
        area = kept_on(grid, self.pattern, x, y)
        cells = painting.block(*area, grid)
        layers = painting.paint(self.under, self.pattern, self.active, cells, area[:2], grid)
        return layers, area

    def put_down(self, layers: Layers, area: Area) -> None:
        self.trail = [*self.trail, (self.shown, self.area)][-_MOST_KEPT:]
        self.shown, self.area = layers, area

    def find(self, layers: Layers) -> bool:
        """Go to the place that they have in a map after undo or redo."""
        if layers == self.shown:
            return True
        for place in self.trail:
            if place[0] == layers:
                self.trail.append((self.shown, self.area))
                self.shown, self.area = place
                return True
        return False


def kept_on(grid: Grid, pattern: Pattern, x: int, y: int) -> Area:
    """Where a block of tiles goes. It stays whole, unless the map is smaller."""
    width, height = min(pattern.width, grid.width), min(pattern.height, grid.height)
    x, y = min(max(x, 0), grid.width - width), min(max(y, 0), grid.height - height)
    return x, y, width, height


def without(
    layers: Layers, area: Area, targets: list[int], game_map: GameMap, never: set[int]
) -> Layers:
    """Close the hole that an area leaves, with the tile that is most common around it.

    never has the tiles of the first layer that run something or lead out of the map.
    """
    grid, result = game_map.grid, dict(layers)
    for layer in targets:
        tiles = layers[layer]
        first = layer == LAYER1
        outside = game_map.fill_tile
        if not first or game_map.world is not None:
            outside = Counter(tiles).most_common(1)[0][0]
        tile = tile_around(tiles, area, grid, outside, never if first else ())
        cells = painting.block(*area, grid)
        result |= painting.paint({layer: tiles}, Pattern.single(tile), layer, cells, (0, 0), grid)
    return result
