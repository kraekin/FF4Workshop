"""Map layouts: rows of tile numbers with repeated tiles packed into runs."""

from ff4workshop.errors import DataError

FIELD_SIZE = 32 * 32
_MAX_RUN = 256
_ROW_END = 0xFF
# World tiles that are always followed by three more tiles of the same picture.
_GROUPS = {
    tile: bytes([tile, *(tile // 16 * 3 + 0x70 + i for i in range(3))])
    for tile in (0x00, 0x10, 0x20, 0x30)
}


def unpack(data: bytes, limit: int | None = None) -> bytes:
    """Unpack runs. The game ignores tiles past the limit, and so does this."""
    result = bytearray()
    i = 0
    while i < len(data) and (limit is None or len(result) < limit):
        value = data[i]
        if value & 0x80:
            if i + 1 >= len(data):
                raise DataError("Map data ends in the middle of a run")
            result += bytes([value & 0x7F]) * (data[i + 1] + 1)
            i += 2
        else:
            result.append(value)
            i += 1
    return bytes(result[:limit])


def pack(tiles: bytes) -> bytes:
    result = bytearray()
    i = 0
    while i < len(tiles):
        tile = tiles[i]
        if tile > 0x7F:
            raise DataError(f"Tile {tile} does not exist. A tileset has 128 tiles.")
        run = 1
        while run < _MAX_RUN and i + run < len(tiles) and tiles[i + run] == tile:
            run += 1
        result += bytes([tile | 0x80, run - 1]) if run > 1 else bytes([tile])
        i += run
    return bytes(result)


def unpack_field(data: bytes) -> bytes:
    """Unpack a field map layout into 1,024 tiles."""
    tiles = unpack(data, FIELD_SIZE)
    if len(tiles) != FIELD_SIZE:
        raise DataError(f"Map layout has {len(tiles)} tiles instead of {FIELD_SIZE}")
    return tiles


def unpack_world_row(data: bytes, grouped: bool = False) -> bytes:
    """Unpack one row of a world map. Rows end with $FF. Only the overworld uses groups."""
    if not data or data[-1] != _ROW_END:
        raise DataError("World map row has no end marker")
    result = bytearray()
    i = 0
    while i < len(data) - 1:
        value = data[i]
        if value == _ROW_END:
            raise DataError("World map row has data after its end marker")
        if value & 0x80:
            result += bytes([value & 0x7F]) * (data[i + 1] + 1)
            i += 2
        else:
            result += _GROUPS[value] if grouped and value in _GROUPS else bytes([value])
            i += 1
    return bytes(result)


def pack_world_row(tiles: bytes, grouped: bool = False) -> bytes:
    """Pack one row of a world map.

    In a grouped map, a tile that starts a group stands for all four. One that is followed by
    something else is stored as a run, because runs are never turned into groups.
    """
    result = bytearray()
    i = 0
    while i < len(tiles):
        tile = tiles[i]
        if grouped and tiles[i : i + 4] == _GROUPS.get(tile):
            result.append(tile)
            i += 4
            continue
        run = 1
        # A run of tile $7F would look like the end marker, so those are stored singly.
        while tile != 0x7F and run < _MAX_RUN and tiles[i + run : i + run + 1] == bytes([tile]):
            run += 1
        if grouped and run == 1 and tile in _GROUPS:
            result += bytes([tile | 0x80, 0])
        else:
            result += pack(tiles[i : i + run])
        i += run
    result.append(_ROW_END)
    return bytes(result)
