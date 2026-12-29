"""Turning a shot of the running game into a Qt image."""

from functools import lru_cache

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter, QRegion, qRgb

from ff4workshop.services.animations.screen import (
    BACKDROP,
    HEIGHT,
    SPRITES,
    WIDTH,
    Ground,
    Screens,
    Sheet,
    Shot,
    Sprite,
    colour_values,
    is_see_through,
    layers,
)
from ff4workshop.services.animations.turned import TurnedGround

_SHEET = 256
_CLEAR = 0


class ShotPicture:
    """Draws shots, and keeps the pictures that the next shot may need again."""

    def __init__(self) -> None:
        self._screens = Screens()
        self._pictures: dict[tuple, QImage] = {}
        self._tables: dict[tuple, list[int]] = {}

    def draw(self, shot: Shot) -> QImage:
        image = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(image)
        for top, lines, mixing in _mixing_strips(shot.mixing):
            back = colour_values(
                shot.colours, BACKDROP, mixing, shot.fixed, shot.brightness
            )[0]  # fmt: skip
            painter.fillRect(0, top, WIDTH, lines, QColor(*back))
        for layer in layers(shot, self._screens):
            if shot.window:
                number = SPRITES if isinstance(layer, tuple) else getattr(layer, "number", 0)
                painter.setClipRegion(_seen(shot.window, _window_of(shot, number)))
            if isinstance(layer, TurnedGround):
                self._draw_turned(painter, shot, layer)
            elif isinstance(layer, Ground):
                self._draw_ground(painter, shot, layer)
            else:
                self._draw_sprites(painter, shot, layer)
        painter.end()
        return image

    def _table(self, shot: Shot, layer: int, mixing: int) -> list[int]:
        key = (shot.colours, layer, mixing, shot.fixed, shot.brightness)
        found = self._tables.get(key)
        if found is None:
            if len(self._tables) > 64:
                self._tables.clear()
                self._pictures.clear()
            values = colour_values(*key)
            found = self._tables[key] = [_CLEAR, *(qRgb(*value) for value in values[1:])]
        return found

    def _picture(self, source: Sheet | Sprite, size: int, table: list[int]) -> QImage:
        key = (source.pixels, id(table))
        found = self._pictures.get(key)
        if found is None:
            if len(self._pictures) > 1024:
                self._pictures.clear()
            image = QImage(source.pixels, size, size, size, QImage.Format.Format_Indexed8)
            image.setColorTable(table)
            # The copy owns its pixels. The original only borrows them.
            found = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            self._pictures[key] = found
        return found

    def _draw_ground(self, painter: QPainter, shot: Shot, ground: Ground) -> None:
        width, height = len(ground.sheets[0]) * _SHEET, len(ground.sheets) * _SHEET
        for strip in ground.strips:
            table = self._table(shot, ground.number, strip.mixing)
            painter.setOpacity(0.5 if is_see_through(shot, strip.mixing, ground.number) else 1)
            line = 0
            while line < strip.lines:
                y = (strip.y + line) % height
                lines = min(strip.lines - line, _SHEET - y % _SHEET)
                x = 0
                while x < WIDTH:
                    at = (strip.x + x) % width
                    across = min(WIDTH - x, _SHEET - at % _SHEET)
                    sheet = ground.sheets[y // _SHEET][at // _SHEET]
                    if not sheet.empty:
                        source = QRect(at % _SHEET, y % _SHEET, across, lines)
                        picture = self._picture(sheet, _SHEET, table)
                        painter.drawImage(QRect(x, strip.top + line, across, lines), picture,
                                          source)  # fmt: skip
                    x += across
                line += lines
        painter.setOpacity(1)

    def _draw_turned(self, painter: QPainter, shot: Shot, ground: TurnedGround) -> None:
        image = QImage(ground.pixels, WIDTH, HEIGHT, WIDTH, QImage.Format.Format_Indexed8)
        image.setColorTable(self._table(shot, 0, shot.mixing[0]))
        painter.drawImage(0, 0, image)

    def _draw_sprites(self, painter: QPainter, shot: Shot, sprites: tuple[Sprite, ...]) -> None:
        if sprites:
            # The battle never mixes sprites on only a part of the screen.
            table = self._table(shot, SPRITES, shot.mixing[0])
            for sprite in sprites:
                painter.drawImage(sprite.x, sprite.y, self._picture(sprite, sprite.size, table))


def _window_of(shot: Shot, layer: int) -> int:
    """How a window hides a part of a layer: 0 not at all, 2 inside of it, 3 around it."""
    if not shot.port(0x212E) >> layer & 1:
        return 0
    choice = shot.port(0x2123 + layer // 2) >> layer % 2 * 4 & 3
    return choice if choice & 2 else 0


@lru_cache(64)
def _seen(window: bytes, kind: int) -> QRegion:
    """The part of the screen where a layer is not hidden."""
    screen = QRegion(0, 0, WIDTH, HEIGHT)
    if not kind:
        return screen
    inside, top = QRegion(), 0
    for line in range(1, HEIGHT + 1):
        here = window[top * 2 : top * 2 + 2]
        if line < HEIGHT and window[line * 2 : line * 2 + 2] == here:
            continue
        if here[0] <= here[1]:
            inside += QRegion(here[0], top, here[1] - here[0] + 1, line - top)
        top = line
    return inside if kind == 3 else screen.subtracted(inside)


def _mixing_strips(mixing: bytes) -> list[tuple[int, int, int]]:
    result, top = [], 0
    for line in range(1, HEIGHT + 1):
        if line == HEIGHT or mixing[line] != mixing[top]:
            result.append((top, line - top, mixing[top]))
            top = line
    return result
