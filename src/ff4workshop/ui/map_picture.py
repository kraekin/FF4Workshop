"""Turning a scene into a Qt image."""

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage, QPainter, qRgb

from ff4workshop.services.scene import BACK1, BACK2, FRONT1, FRONT2, SIZE, Scene
from ff4workshop.services.sprites import HEIGHT, WIDTH

_CLEAR = 0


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

    def draw(self) -> QImage:
        """Combine the layers in the order the game does."""
        scene = self.scene
        table = colour_table(scene.colours)
        parts: list[QImage | None] = []
        for number, pixels in enumerate(scene.pictures):
            shown = self.show_layer2 if number in (BACK2, FRONT2) else self.show_layer1
            parts.append(indexed_image(bytes(pixels), SIZE, SIZE, table) if shown else None)
        characters = self._characters()
        result = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32_Premultiplied)
        result.fill(QColor(*scene.colours[0]))
        front2 = parts[FRONT2]
        if front2 and scene.map.translucent:
            front2 = self._see_through(front2, (parts[BACK1], characters, parts[FRONT1]))
        painter = QPainter(result)
        self._draw_layer2(painter, parts[BACK2])
        for image in (parts[BACK1], characters):
            if image:
                painter.drawImage(0, 0, image)
        self._draw_layer2(painter, front2)
        if parts[FRONT1]:
            painter.drawImage(0, 0, parts[FRONT1])
        painter.end()
        return result

    def _see_through(self, layer: QImage, behind: tuple[QImage | None, ...]) -> QImage:
        """Make the layer half transparent, but only where something is behind it."""
        cover = _empty()
        painter = QPainter(cover)
        for image in behind:
            if image:
                painter.drawImage(0, 0, image)
        painter.end()
        result = layer.copy()
        x, y = self.scene.layer2_offset()
        painter = QPainter(result)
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
