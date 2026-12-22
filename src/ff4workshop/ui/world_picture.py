"""Drawing the part of a world map that can be seen.

A whole world would be a picture of 4,096 by 4,096. Instead, every row of pixels of every
tile is kept ready, at the size it is shown, and the visible rows are joined from those.
"""

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from ff4workshop.services.tiles import TILE_COUNT
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui.map_picture import TILE, colour_table

_BYTES = 4


class WorldPicture:
    def __init__(self, scene: WorldScene) -> None:
        self.scene = scene
        self.size = QSize(scene.map.grid.width * TILE, scene.map.grid.height * TILE)
        self.show_layer1 = self.show_layer2 = self.show_characters = True
        self.show_hidden = False
        self.chosen_npc: int | None = None
        self._lines: dict[int, list[list[bytes]]] = {}
        """For each size of a tile: its rows of pixels, for every tile."""
        self._revision = -1
        self._region: tuple = ()
        self._image = QImage()
        self._pixels = b""
        """The image only borrows its pixels, so they are kept here."""

    def draw(self) -> None:
        """Forget what was drawn, because something looks different."""
        if self._revision != self.scene.revision:
            self._lines.clear()
            self._revision = self.scene.revision
        self._region = ()

    def paint(self, layer: int, cells: dict[int, int]) -> QRect:
        """Put tiles on the map. Return the area that changed."""
        self.scene.paint(layer, cells)
        self._region = ()
        places = [self.scene.map.grid.place(cell) for cell in cells]
        if not places:
            return QRect()
        columns, rows = [x for x, _ in places], [y for _, y in places]
        first = QPoint(min(columns) * TILE, min(rows) * TILE)
        size = QSize(max(columns) - min(columns) + 1, max(rows) - min(rows) + 1) * TILE
        return QRect(first, size)

    def render(self, painter: QPainter, origin: QPoint, zoom: float, clip: QRect) -> None:
        """Draw the tiles inside a part of the window."""
        grid, size = self.scene.map.grid, int(TILE * zoom)
        left = max(0, (clip.left() - origin.x()) // size)
        top = max(0, (clip.top() - origin.y()) // size)
        right = min(grid.width, (clip.right() - origin.x()) // size + 1)
        bottom = min(grid.height, (clip.bottom() - origin.y()) // size + 1)
        if left >= right or top >= bottom:
            return
        width, height = right - left, bottom - top
        target = QRect(left * size, top * size, width * size, height * size)
        target.translate(origin)
        if self.show_layer1:
            region = (left, top, width, height, min(size, TILE))
            if region != self._region:
                self._join(*region)
                self._region = region
            painter.drawImage(target, self._image)
        else:
            painter.fillRect(target, QColor(*self.scene.colours[0]))

    def _join(self, left: int, top: int, width: int, height: int, size: int) -> None:
        tiles, across = self.scene.map.layer1, self.scene.map.grid.width
        lines, parts = self._sheet(size), []
        for row in range(top, top + height):
            start = row * across + left
            cells = tiles[start : start + width]
            parts += [b"".join(map(line.__getitem__, cells)) for line in lines]
        self._pixels = b"".join(parts)
        self._image = QImage(
            self._pixels, width * size, height * size, width * size * _BYTES,
            QImage.Format.Format_RGB32,
        )  # fmt: skip

    def _sheet(self, size: int) -> list[list[bytes]]:
        """Every tile at a size, as pixels: first by row, then by tile."""
        if size not in self._lines:
            pixels = b"".join(row for rows in self.scene.tiles.behind for row in rows)
            sheet = QImage(pixels, TILE, TILE * TILE_COUNT, TILE, QImage.Format.Format_Indexed8)
            table = colour_table(self.scene.colours)
            table[0] = QColor(*self.scene.colours[0]).rgb()
            sheet.setColorTable(table)
            image = sheet.convertToFormat(QImage.Format.Format_RGB32)
            if size != TILE:
                image = image.scaled(
                    size, size * TILE_COUNT, Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ).convertToFormat(QImage.Format.Format_RGB32)  # fmt: skip
            data, length = bytes(image.constBits()), size * _BYTES
            self._lines[size] = [
                [data[(tile * size + row) * length :][:length] for tile in range(TILE_COUNT)]
                for row in range(size)
            ]
        return self._lines[size]
