"""Drawing text in the game's windows, as colour numbers from 0 to 3."""

from collections.abc import Sequence

from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.project.session import Session
from ff4workshop.services.text_layout import COLUMNS, ROWS, SPACE, Page

_TOP, _MIDDLE, _BOTTOM = (0x16, 0x17, 0x18), (0x19, SPACE, 0x1A), (0x1B, 0x1C, 0x1D)
_BACK = 1
"""The colour the player can choose. A new game starts with a dark blue."""
_WINDOW_COLOUR = bytes((0, 0x30))
_MARGIN = 1
"""Free columns between the border and the text of a dialogue."""


class TextPicture:
    def __init__(self, session: Session) -> None:
        self._session = session

    @property
    def colours(self) -> list[tuple[int, int, int]]:
        colours = unpack_palette(self._session.entries("windowPalette")[0][:8])
        colours[_BACK] = unpack_palette(_WINDOW_COLOUR)[0]
        return [to_rgb(colour) for colour in colours]

    def dialogue(self, page: Page) -> tuple[bytes, int, int]:
        """The pixels, width and height of a page in its window."""
        return self.box([page.row(row) for row in range(ROWS)], COLUMNS)

    def box(self, rows: Sequence[bytes], width: int) -> tuple[bytes, int, int]:
        """A window like that of a dialogue, for any number of rows."""
        return self._window(rows, width, _MARGIN)

    def row(self, tiles: bytes, width: int) -> tuple[bytes, int, int]:
        """A window with one row."""
        return self._window([tiles], width, 0)

    def rows(self, rows: Sequence[bytes], width: int) -> tuple[bytes, int, int]:
        """Rows without a window around them, and an empty one above and below."""
        lines = [row[:width].ljust(width, bytes([SPACE])) for row in (b"", *rows, b"")]
        return self._draw(lines)

    def _window(self, rows: Sequence[bytes], width: int, margin: int) -> tuple[bytes, int, int]:
        inside = width + 2 * margin
        lines = [_line(_TOP, inside)]
        for row in rows:
            space = bytes([SPACE]) * margin
            text = space + row[:width].ljust(width, bytes([SPACE])) + space
            # Every row of letters has an empty one above it.
            lines += [_line(_MIDDLE, inside), bytes((_MIDDLE[0],)) + text + bytes((_MIDDLE[2],))]
        lines.append(_line(_BOTTOM, inside))
        return self._draw(lines)

    def _draw(self, lines: Sequence[bytes]) -> tuple[bytes, int, int]:
        font = unpack_tiles(b"".join(self._graphics()), 2)
        pixels = bytearray()
        for line in lines:
            for y in range(8):
                for tile in line:
                    at = tile * 64 + y * 8
                    pixels += font[at : at + 8]
        return bytes(pixels), len(lines[0]) * 8, len(lines) * 8

    def _graphics(self) -> list[bytes]:
        entries = self._session.entries("windowGraphics")
        return [entries[index] for index in range(len(entries))]


def _line(parts: tuple[int, int, int], inside: int) -> bytes:
    return bytes((parts[0], *[parts[1]] * inside, parts[2]))
