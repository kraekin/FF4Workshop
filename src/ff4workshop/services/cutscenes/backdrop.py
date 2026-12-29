"""What is behind the objects of a cutscene: a world map from above, or a map with rooms."""

from collections import OrderedDict
from dataclasses import replace
from functools import lru_cache
from operator import itemgetter

from ff4workshop.codecs.graphics import from_rgb
from ff4workshop.model.cutscene import Cutscene, Effect
from ff4workshop.model.maps import FIRST_WORLD_MAP, Facing, Npc
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.map_tiles import MapTiles
from ff4workshop.services.cutscenes.motion import CameraView, layer_at
from ff4workshop.services.cutscenes.zoom import CAMERA, LINES, MAP_MIDDLE, MIDDLE_X, Zoom
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import BACK1, BACK2, CELLS, FRONT1, FRONT2, SIZE, Scene, open_scene
from ff4workshop.services.sprites import HEIGHT as SPRITE_HEIGHT
from ff4workshop.services.sprites import WIDTH as SPRITE_WIDTH
from ff4workshop.services.sprites import SpriteImage, Sprites
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.services.world_tiles import WorldTileSet

_WIDTH = 256
_TILE, _PIECE = 16, 8
_PARTY_HIGHER = 3
"""The party is drawn so many pixels above its tile."""
LEADER = 0
"""The preview shows Cecil as the party. The game shows whoever the player has chosen."""
_LOADED = 64
"""The game has so many tiles of a world in memory, in each direction."""
_BEFORE = 31
"""And so many of them are to the left of the camera, or above it."""
_ROWS_KEPT = 1500
_ROOM_LINE = 1
"""A background is shown one line later than sprites."""
_FIRST_OBJECT_COLOUR = 128
Changes = tuple[Effect, ...]


class Backdrops:
    """The maps of the cutscenes, kept until something about them changes."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._maps = Maps(session)
        self._worlds: dict[int, World] = {}
        self._rooms: dict[int, Room] = {}
        self._flat: dict[int, WorldScene] = {}
        """The worlds as the map editor shows them."""

    def forget(self) -> None:
        self._worlds.clear()
        self._rooms.clear()

    def of(self, scene: Cutscene) -> "World | Room":
        return self.room(scene.room) if scene.is_room else self.world(scene.world)

    def world(self, number: int) -> "World":
        game_map = self._maps.get(FIRST_WORLD_MAP + number)
        found = self._worlds.get(number)
        if found is None or found.tiles != game_map.layer1:
            tileset = WorldTileSet(self._session, number)
            found = self._worlds[number] = World(tileset, game_map.layer1, game_map.grid.width)
        return found

    def tiles(self, scene: Cutscene) -> MapTiles:
        """What a cutscene can put on its map."""
        if scene.is_room:
            found = self.room(scene.room).scene
        else:
            game_map = self._maps.get(FIRST_WORLD_MAP + scene.world)
            found = self._flat.get(scene.world)
            if found is None or found.map != game_map or not found.is_current():
                found = self._flat[scene.world] = open_scene(self._maps, game_map)
        return MapTiles(found, found.tiles.corners, found.map.grid.width - 1)

    def room(self, number: int) -> "Room":
        game_map = self._maps.get(number)
        found = self._rooms.get(number)
        if found is None or found.scene.map != game_map or not found.scene.is_current():
            self._rooms.clear()
            found = self._rooms[number] = Room(Scene(self._maps, game_map), self._party())
        return found

    def _party(self) -> SpriteImage:
        """The one who is seen as the party, facing down."""
        someone = Npc(0, 0, 0, 0, LEADER, Facing.DOWN, 0, 0, False, False, False, True)
        return Sprites(self._session).draw(someone, 0)


class Room:
    """A map with rooms. The party is in the middle of the screen."""

    def __init__(self, scene: Scene, party: SpriteImage) -> None:
        self.scene, self._party = scene, party
        self.npc_palettes = scene.map.npc_palettes
        self._changes: Changes = ()
        self._revision = -1
        self._pictures: list = []

    def colours(self, time: int) -> list[int]:
        self.scene.advance(time)
        return [from_rgb(*colour) for colour in self.scene.colours]

    def ground(
        self, zoom: Zoom, scene: Cutscene, camera: CameraView, time: int, shake: int,
        changes: Changes,
    ) -> bytearray:  # fmt: skip
        self.scene.advance(time)
        self._prepare(changes)
        left, top = camera.x - CAMERA + shake, camera.y - CAMERA + _ROOM_LINE
        across, down = self.scene.layer2_offset()
        view = layer_at(scene, time)
        if view:
            across, down = view.right, view.down
        layers = [(self._pictures[BACK2], left - across, top - down)]
        front = []
        if view is None or not view.alone:
            layers.append((self._pictures[BACK1], left, top))
            front.append((self._pictures[FRONT1], left, top))
        if not self.scene.map.translucent:
            front.insert(0, (self._pictures[FRONT2], left - across, top - down))
        result = _stacked(layers)
        party = replace(self._party, x=camera.x, y=camera.y - _PARTY_HIGHER)
        self._put_characters(result, left, top - _ROOM_LINE, party)
        return _stacked([(result, 0, 0), *front])

    def _prepare(self, changes: Changes) -> None:
        if self._pictures and (changes, self.scene.revision) == (self._changes, self._revision):
            return
        self._changes, self._revision = changes, self.scene.revision
        self._pictures = list(self.scene.pictures)
        if not changes:
            return
        self._pictures[BACK1] = bytearray(self._pictures[BACK1])
        self._pictures[FRONT1] = bytearray(self._pictures[FRONT1])
        for x, y, word in _pieces(changes):
            at = (y * SIZE + x) * _PIECE
            for part, picture in enumerate((BACK1, FRONT1)):
                rows = self.scene.tiles.piece(word, part)
                for line, row in enumerate(rows):
                    start = at + line * SIZE
                    self._pictures[picture][start : start + _PIECE] = row

    def _put_characters(self, pixels: bytearray, left: int, top: int, party: SpriteImage) -> None:
        for sprite in (*self.scene.sprites, party):
            x, y = sprite.x - left, sprite.y - top
            for line in range(SPRITE_HEIGHT):
                if not 0 <= y + line < LINES:
                    continue
                for column in range(max(-x, 0), min(SPRITE_WIDTH, _WIDTH - x)):
                    if value := sprite.pixels[line * SPRITE_WIDTH + column]:
                        at = (y + line) * _WIDTH + x + column
                        pixels[at] = _FIRST_OBJECT_COLOUR + value


def _pieces(changes: Changes):
    """Where each new piece is, counted in pieces, and which one it is."""
    for effect in changes:
        x, y, across, _, *pieces = effect.values
        for i, piece in enumerate(pieces):
            yield x * 2 + i % (across * 2), y * 2 + i // (across * 2), piece


def _stacked(layers: list) -> bytearray:
    """One screen of several pictures, the first of them behind the others."""
    result = bytearray()
    for line in range(LINES):
        row = None
        for picture, left, top in layers:
            width = _WIDTH if len(picture) == _WIDTH * LINES else SIZE
            at, x = (top + line) % (len(picture) // width) * width, left % width
            now = picture[at + x : at + min(x + _WIDTH, width)]
            now += picture[at : at + _WIDTH - len(now)]
            row = now if row is None else _over(now, row)
        result += row
    return result


def _over(front: bytes, behind: bytes) -> bytes:
    if not any(front):
        return behind
    if all(front):
        return front
    return bytes(a or b for a, b in zip(front, behind, strict=True))


class World:
    """A world map as rows of pixels, made when they are needed."""

    npc_palettes = (0, 0)

    def __init__(self, tileset: WorldTileSet, tiles: bytes, width: int) -> None:
        self.tileset, self.tiles, self.width = tileset, tiles, width
        self._rows: OrderedDict[int, bytes] = OrderedDict()
        self._changes: Changes = ()
        self._changed: dict[int, list[tuple[int, int]]] = {}

    def colours(self, time: int) -> list[int]:
        return self.tileset.game_colours(time)

    def ground(
        self, zoom: Zoom, scene: Cutscene, camera: CameraView, time: int, shake: int,
        changes: Changes,
    ) -> bytearray:  # fmt: skip
        view = zoom.view(scene.angle, camera.fine)
        if self.tileset.advance(time + 1):
            self._rows.clear()
        if changes != self._changes:
            self._prepare(changes)
        left = camera.x - CAMERA
        middle_x = left + MIDDLE_X
        middle_y = camera.y + MAP_MIDDLE
        first_x, first_y = (camera.x >> 4) - _BEFORE, (camera.y >> 4) - _BEFORE
        result = bytearray()
        for line, down in enumerate(view.rows):
            y = _loaded(middle_y + down, first_y)
            row = self._row(y % (self.width * _TILE), first_x)
            result.extend(
                _offsets(view.sizes[line], (middle_x + shake - first_x * _TILE) % 1024)(row)
            )
        return result

    def _prepare(self, changes: Changes) -> None:
        self._changes, self._changed = changes, {}
        for x, y, piece in _pieces(changes):
            y %= self.width * 2
            self._changed.setdefault(y, []).append((x, piece & 0xFF))
        self._rows.clear()

    def _row(self, y: int, first: int) -> bytes:
        """The 1024 pixels that the game has in memory of a row, from a tile on."""
        key = y << 16 | first & 0xFFFF
        found = self._rows.get(key)
        if found is None:
            start, width = (y >> 4) * self.width, self.width
            first %= width
            tiles = self.tiles[start : start + width] * 2
            behind, line = self.tileset.behind, y & 15
            tiles = tiles[first : first + _LOADED]
            found = b"".join([behind[tile][line] for tile in tiles])
            if new := self._changed.get(y >> 3):
                found = self._with_changes(found, new, y & 7, first)
            self._rows[key] = found
            if len(self._rows) > _ROWS_KEPT:
                self._rows.popitem(last=False)
        return found

    def _with_changes(self, row: bytes, new: list, line: int, first: int) -> bytes:
        result = bytearray(row)
        for x, piece in new:
            at = (x - first * 2) % (self.width * 2) * _PIECE
            if at < len(result):
                pixels = self.tileset.graphic(piece)
                result[at : at + _PIECE] = pixels[line * _PIECE : (line + 1) * _PIECE]
        return bytes(result)


def _loaded(place: int, first: int) -> int:
    """The game has only a part of the map in memory, and shows it over and over."""
    start = first * _TILE
    return (place - start) % (_LOADED * _TILE) + start


@lru_cache(20_000)
def _offsets(size: int, middle: int) -> itemgetter:
    return itemgetter(*((middle + (size * (x - MIDDLE_X) >> 8)) % 1024 for x in range(_WIDTH)))


assert SIZE == CELLS * _TILE
