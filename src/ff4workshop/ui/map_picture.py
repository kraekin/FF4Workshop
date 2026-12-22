"""Turning a scene into a Qt image."""

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtGui import QColor, QImage, QPainter, qRgb

from ff4workshop.services.painting import Pattern
from ff4workshop.services.scene import BACK1, BACK2, CELLS, FRONT1, FRONT2, PARTS, SIZE, Scene
from ff4workshop.services.sprites import HEIGHT, WIDTH

_CLEAR = 0
WALK_COLOURS = {"blocked": QColor(229, 83, 75, 110), "lower": QColor(88, 166, 255, 90)}


def colour_table(colours: list[tuple[int, int, int]]) -> list[int]:
    """Colour number zero is always transparent."""
    return [_CLEAR, *(qRgb(*colour) for colour in colours[1:])]


def indexed_image(pixels: bytes, width: int, height: int, table: list[int]) -> QImage:
    image = QImage(pixels, width, height, width, QImage.Format.Format_Indexed8)
    image.setColorTable(table)
    # The copy owns its pixels. The original only borrows them.
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


class MapPicture:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene
        self.show_layer1 = True
        self.show_layer2 = True
        self.show_characters = True
        self.show_hidden = False
        self.chosen_npc: int | None = None
        """The list position of a selected character, drawn even if hidden."""

        self._parts: list[QImage] = []
        self._revision = -1
        self.image = _empty()

    def draw(self) -> QImage:
        """Combine the layers in the order the game does."""
        scene = self.scene
        if self._revision != scene.revision:
            table = colour_table(scene.colours)
            self._parts = [
                indexed_image(bytes(pixels), SIZE, SIZE, table) for pixels in scene.pictures
            ]
            self._revision = scene.revision
        self.image = _empty()
        self._combine(QRect(0, 0, SIZE, SIZE))
        return self.image

    def paint(self, layer: int, cells: dict[int, int]) -> QRect:
        """Put tiles on a layer and redraw only those. Return the area that changed."""
        scene = self.scene
        characters_changed = scene.paint(layer, cells)
        if self._revision != scene.revision or (layer and scene.scrolls):
            self._revision = -1
            self.draw()
            return QRect(0, 0, SIZE, SIZE)
        table = colour_table(scene.colours)
        area = QRect()
        for part, sheet in zip(PARTS[layer], (scene.tiles.behind, scene.tiles.front), strict=True):
            painter = QPainter(self._parts[part])
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            images = {
                tile: indexed_image(b"".join(sheet[tile]), 16, 16, table)
                for tile in set(cells.values())
            }
            for cell, tile in cells.items():
                at = QPoint(cell % CELLS * 16, cell // CELLS * 16)
                painter.drawImage(at, images[tile])
                area = area.united(QRect(at, QSize(16, 16)))
            painter.end()
        if characters_changed:
            area = QRect(0, 0, SIZE, SIZE)
        self._combine(area)
        return area

    def _combine(self, area: QRect) -> None:
        scene = self.scene
        shown = (self.show_layer2, self.show_layer1) * 2
        parts = [part if on else None for part, on in zip(self._parts, shown, strict=True)]
        characters = self._characters()
        front2 = parts[FRONT2]
        if front2 and scene.map.translucent:
            front2 = self._see_through(front2, (parts[BACK1], characters, parts[FRONT1]), area)
        painter = QPainter(self.image)
        painter.setClipRect(area)
        painter.fillRect(area, QColor(*scene.colours[0]))
        self._draw_layer2(painter, parts[BACK2])
        for image in (parts[BACK1], characters):
            if image:
                painter.drawImage(0, 0, image)
        self._draw_layer2(painter, front2)
        if parts[FRONT1]:
            painter.drawImage(0, 0, parts[FRONT1])
        painter.end()

    def _see_through(self, layer: QImage, behind: tuple[QImage | None, ...], area: QRect) -> QImage:
        """Make the layer half transparent, but only where something is behind it."""
        x, y = self.scene.layer2_offset()
        clipped = not (x or y)
        cover = _empty()
        painter = QPainter(cover)
        if clipped:
            painter.setClipRect(area)
        for image in behind:
            if image:
                painter.drawImage(0, 0, image)
        painter.end()
        result = layer.copy()
        painter = QPainter(result)
        if clipped:
            painter.setClipRect(area)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        painter.setOpacity(0.5)
        for at in _wrapped(-x % SIZE, -y % SIZE):
            painter.drawImage(at, cover)
        painter.end()
        return result

    def _draw_layer2(self, painter: QPainter, image: QImage | None) -> None:
        if image:
            for at in _wrapped(*self.scene.layer2_offset()):
                painter.drawImage(at, image)

    def _characters(self) -> QImage | None:
        if not self.show_characters:
            return None
        result = _empty()
        table = colour_table(self.scene.sprite_colours)
        painter = QPainter(result)
        # The first character in the list is in front.
        for sprite in reversed(self.scene.sprites):
            shown = sprite.npc.visible_at_start
            if not shown and not self.show_hidden and sprite.npc.index != self.chosen_npc:
                continue
            painter.setOpacity(1.0 if shown else 0.55)
            painter.drawImage(
                sprite.x, sprite.y, indexed_image(sprite.pixels, WIDTH, HEIGHT, table)
            )
        painter.end()
        return result


def _empty() -> QImage:
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    return image


def _wrapped(x: int, y: int) -> list[QPoint]:
    """Where to draw a picture so that it repeats past its edges."""
    across = (x, x - SIZE) if x else (0,)
    down = (y, y - SIZE) if y else (0,)
    return [QPoint(a, b) for a in across for b in down]


def pattern_image(scene: Scene, pattern: Pattern) -> QImage:
    """A block of tiles, as it will look on the map."""
    table = colour_table(scene.colours)
    size = QSize(pattern.width * 16, pattern.height * 16)
    result = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(0)
    painter = QPainter(result)
    # Layer 2 is behind layer 1.
    ordered = sorted(pattern.layers, key=lambda item: -(item[0] or 0))
    for sheet in (scene.tiles.behind, scene.tiles.front):
        for _, tiles in ordered:
            for index, tile in enumerate(tiles):
                at = QPoint(index % pattern.width * 16, index // pattern.width * 16)
                painter.drawImage(at, indexed_image(b"".join(sheet[tile]), 16, 16, table))
    painter.end()
    return result


def walking_image(scene: Scene) -> QImage:
    """Colours over the tiles that cannot be walked on, or only at the lower level."""
    image = _empty()
    painter = QPainter(image)
    for index in range(CELLS * CELLS):
        x, y = index % CELLS, index // CELLS
        flags = scene.floor(x, y)
        kind = None
        if flags and not flags.walkable:
            kind = "blocked"
        elif flags and not flags.upper:
            kind = "lower"
        if kind:
            painter.fillRect(x * 16, y * 16, 16, 16, WALK_COLOURS[kind])
    painter.end()
    return image
