"""SNES tiles and colours. Tiles unpack to 64 colour numbers each, row by row."""

from ff4workshop.errors import DataError


def _spread(shift: int) -> list[int]:
    """For each byte, its 8 pixels as a 64-bit number with one byte per pixel."""
    table = []
    for value in range(256):
        pixels = [(value >> (7 - x) & 1) << shift for x in range(8)]
        table.append(int.from_bytes(bytes(pixels), "big"))
    return table


_PLANES = [_spread(plane) for plane in range(4)]


def tile_size(depth: int) -> int:
    if depth not in (2, 3, 4):
        raise DataError(f"Unsupported colour depth: {depth}")
    return depth * 8


def _plane_offsets(depth: int, row: int) -> list[int]:
    pairs = [row * 2, row * 2 + 1]
    if depth == 3:
        return [*pairs, 16 + row]
    if depth == 4:
        return [*pairs, 16 + row * 2, 17 + row * 2]
    return pairs


def unpack_tiles(data: bytes, depth: int) -> bytes:
    """Unpack planar tiles. The data must be a whole number of tiles."""
    size = tile_size(depth)
    if len(data) % size:
        raise DataError(f"Graphics data is not a whole number of {depth}bpp tiles")
    rows = [_plane_offsets(depth, row) for row in range(8)]
    result = bytearray()
    for start in range(0, len(data), size):
        for offsets in rows:
            pixels = 0
            for plane, offset in enumerate(offsets):
                pixels |= _PLANES[plane][data[start + offset]]
            result += pixels.to_bytes(8, "big")
    return bytes(result)


def pack_tiles(pixels: bytes, depth: int) -> bytes:
    size = tile_size(depth)
    if len(pixels) % 64:
        raise DataError("Graphics must be a whole number of 8 by 8 tiles")
    if pixels and max(pixels) >= 1 << depth:
        raise DataError(f"Colour {max(pixels)} does not fit in {depth}bpp graphics")
    result = bytearray(len(pixels) // 64 * size)
    for tile in range(len(pixels) // 64):
        for row in range(8):
            line = pixels[tile * 64 + row * 8 : tile * 64 + row * 8 + 8]
            for plane, offset in enumerate(_plane_offsets(depth, row)):
                value = 0
                for pixel in line:
                    value = value << 1 | (pixel >> plane & 1)
                result[tile * size + offset] = value
    return bytes(result)


def unpack_linear4(data: bytes) -> bytes:
    """Unpack world map graphics: two pixels to a byte, low half first."""
    return bytes(pixel for value in data for pixel in (value & 0x0F, value >> 4))


def pack_linear4(pixels: bytes) -> bytes:
    if len(pixels) % 2 or (pixels and max(pixels) > 0x0F):
        raise DataError("World graphics need an even number of colours from 0 to 15")
    return bytes(a | b << 4 for a, b in zip(pixels[::2], pixels[1::2], strict=True))


def unpack_palette(data: bytes) -> list[int]:
    """Return raw 15-bit SNES colours. The unused top bit is kept."""
    if len(data) % 2:
        raise DataError("A palette must have two bytes for each colour")
    return [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]


def pack_palette(colours: list[int]) -> bytes:
    return b"".join(colour.to_bytes(2, "little") for colour in colours)


def to_rgb(colour: int) -> tuple[int, int, int]:
    """Convert a SNES colour to 8-bit red, green and blue."""
    red, green, blue = (colour >> shift & 0x1F for shift in (0, 5, 10))
    return tuple(value << 3 | value >> 2 for value in (red, green, blue))


def from_rgb(red: int, green: int, blue: int) -> int:
    return red >> 3 | green >> 3 << 5 | blue >> 3 << 10
