"""Changes to the tiles of the map, as the game puts them into its memory for pictures.

The game only has the part of the map around the camera there, and uses the same places again for
the rest. So a change is sent when its tiles are there, and once more whenever they come back.
"""

from collections import defaultdict, deque
from collections.abc import Iterator, Mapping

from ff4workshop.model.cutscene import Cutscene, Effect, Kind
from ff4workshop.services.cutscenes.motion import camera_at, of_kind

LOADED = 64
"""The game has so many tiles of a world in memory, in each direction."""
BEFORE = 31
"""And so many of them are to the left of the camera, or above it."""
_RELOADED = (1, 63), (1, 62)
"""When the camera gets to the tile before or after this one, the game loads this column from the
map again, and this row. Counted from the first one in memory."""
_WIDTHS = 256, 256, 64
_ROOM_WIDTH, _ROOM_ROWS, _ROOM_ABOVE = 32, 16, 7
"""A map with rooms is so wide. The game has so many of its rows, and so many above the party."""
_ROOM_MAP, _HALF_MAP = 0x1800, 0x400
"""Where layer 1 is: 32 by 32 pieces, and the other half of each row behind them."""
_ROOM_LINE, _WORLD_LINE = 32, 128
_WORDS, _DOWNWARD = 0x80, {_ROOM_LINE: 1, _WORLD_LINE: 2}
"""How the console counts on after each piece."""
_LAST, _COUNT = 0xFF, 3
_MOST, _MOST_IN_RUN = 250, 100
"""How many bytes one command can have, and how many pieces are in one run."""
_RUN_TIME = 330
_PIECE_TIMES, _TIMES = (125, 150), (16_000, 20_000)
"""How long the game needs for a run and for a piece, and how long it has for all of them while the
console does not draw: on a world and on a map with rooms, in clocks of the console. There are
51,900 of them, and the rest of its work needs up to 31,000 on a world."""
Cells = dict[tuple[int, int], int]
"""Pieces of 8 by 8 pixels, by their place on the map."""


def tile_changes(scene: Cutscene) -> Iterator[tuple[int, bytes]]:
    """The data for the player, and when it needs that. There is one at most for each screen."""
    starts: dict[int, Cells] = defaultdict(dict)
    for effect in of_kind(scene, Kind.TILES):
        starts[effect.start].update(_cells(scene, effect))
    if not starts:
        return
    waiting: deque[bytes] = deque()
    there: Cells = {}
    before = None
    for time in range(min(starts), scene.length):
        new = starts.get(time, {})
        there |= new
        first = _first_loaded(scene, time)
        if new or first != before:
            moved = (0, 0) if before is None else (first[0] - before[0], first[1] - before[1])
            waiting += _packed(scene, {
                cell: piece for cell, piece in there.items()
                if _is_sent(scene, cell, first, moved, cell in new)
            })  # fmt: skip
            before = first
        if waiting:
            yield time, waiting.popleft()


def _cells(scene: Cutscene, effect: Effect) -> Cells:
    x, y, across, _, *pieces = effect.values
    size = 2 * (_ROOM_WIDTH if scene.is_room else _WIDTHS[scene.world])
    return {
        ((x * 2 + i % (across * 2)) % size, (y * 2 + i // (across * 2)) % size): piece
        for i, piece in enumerate(pieces)
    }


def _first_loaded(scene: Cutscene, time: int) -> tuple[int, int]:
    """The first tile that the game has in memory."""
    camera = camera_at(scene, time)
    if scene.is_room:
        return 0, (camera.y >> 4) - _ROOM_ABOVE
    return (camera.x >> 4) - BEFORE, (camera.y >> 4) - BEFORE


def _is_sent(
    scene: Cutscene, cell: tuple[int, int], first: tuple[int, int], moved: tuple[int, int],
    is_new: bool,
) -> bool:  # fmt: skip
    if scene.is_room:
        return is_new and (cell[1] // 2 - first[1]) % _ROOM_WIDTH < _ROOM_ROWS
    width = _WIDTHS[scene.world]
    places = [(cell[i] // 2 - first[i]) % width for i in (0, 1)]
    if any(place >= LOADED for place in places):
        return False
    return is_new or any(
        by and place == lines[by > 0]
        for place, by, lines in zip(places, moved, _RELOADED, strict=True)
    )


def _packed(scene: Cutscene, cells: Cells) -> list[bytes]:
    """As few bytes as possible, in parts that the game can send at once."""
    if not cells:
        return []
    line = _ROOM_LINE if scene.is_room else _WORLD_LINE
    places = {_place(scene, *cell): piece for cell, piece in cells.items()}
    ways = [_runs(scene, places, step, line) for step in (1, line)]
    piece_time, most = _PIECE_TIMES[scene.is_room], _TIMES[scene.is_room]
    result, now, time = [], b"", 0
    for run in min(ways, key=lambda runs: sum(map(len, runs))):
        needed = _RUN_TIME + run[_COUNT] * piece_time
        if now and (len(now) + len(run) > _MOST or time + needed > most):
            result.append(now + bytes((_LAST,)))
            now, time = b"", 0
        now, time = now + run, time + needed
    return [*result, now + bytes((_LAST,))]


def _place(scene: Cutscene, x: int, y: int) -> int:
    if not scene.is_room:
        return y % _WORLD_LINE * _WORLD_LINE + x % _WORLD_LINE
    half, column = divmod(x, _ROOM_LINE)
    return _ROOM_MAP + half * _HALF_MAP + y % _ROOM_LINE * _ROOM_LINE + column


def _runs(scene: Cutscene, places: Mapping[int, int], step: int, line: int) -> list[bytes]:
    """Each run: how to count, where, how many pieces, and the pieces."""
    how = (_WORDS if scene.is_room else 0) | (0 if step == 1 else _DOWNWARD[line])
    size = 2 if scene.is_room else 1
    result: list[bytes] = []
    done: set[int] = set()
    for start in sorted(places):
        if start in done:
            continue
        run = [start]
        while (after := run[-1] + step) in places and len(run) < _MOST_IN_RUN:
            if step == 1 and after % line == 0:
                break
            if scene.is_room and after // _HALF_MAP != start // _HALF_MAP:
                break
            run.append(after)
        done.update(run)
        pieces = (places[at] & (1 << 8 * size) - 1 for at in run)
        result.append(
            bytes((how, start & 0xFF, start >> 8, len(run)))
            + b"".join(piece.to_bytes(size, "little") for piece in pieces)
        )
    return result
