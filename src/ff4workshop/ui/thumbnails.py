"""Small pictures of the pages for lists."""

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.model.data_refs import SPRITE_PICTURE, DataRef
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.pages import Page
from ff4workshop.services.pictures.parts import parts_of
from ff4workshop.ui.pixel_paint import drawing_image, picture_colours

SIZE = QSize(32, 32)
_MOST_COLOURS = 16


def _cropped(image: QImage) -> QImage:
    """Without the empty edges. A quarter of the pixels is enough to find them."""
    small = image.scaled(image.width() // 4 or 1, image.height() // 4 or 1)
    used = [
        (x, y) for y in range(small.height()) for x in range(small.width())
        if small.pixelColor(x, y).alpha()
    ]  # fmt: skip
    if not used:
        return image
    across, down = zip(*used, strict=True)
    area = QRect(
        min(across) * 4, min(down) * 4,
        (max(across) - min(across) + 1) * 4, (max(down) - min(down) + 1) * 4,
    )  # fmt: skip
    return image.copy(area.adjusted(-4, -4, 4, 4).intersected(image.rect()))


class Thumbnails:
    def __init__(self, book: PictureBook) -> None:
        self._book = book
        self._made: dict[DataRef, QIcon] = {}
        self._fresh: set[DataRef] = set()

    def ready(self, ref: DataRef) -> QIcon | None:
        """One that was made before, even if it is out of date."""
        return self._made.get(ref)

    def is_fresh(self, ref: DataRef) -> bool:
        return ref in self._fresh

    def of(self, ref: DataRef) -> QIcon:
        if ref not in self._fresh:
            self._fresh.add(ref)
            self._made[ref] = self._make(self._book.pages[ref])
        return self._made[ref]

    def forget(self) -> None:
        """Graphics or colours have changed."""
        self._fresh.clear()

    def _make(self, page: Page) -> QIcon:
        result = QPixmap(SIZE)
        result.fill(Qt.GlobalColor.transparent)
        painter, whole = QPainter(result), QRect(0, 0, SIZE.width(), SIZE.height())
        values = self._book.colour_values(page.colours[0])
        if not page.views:
            _paint_colours(painter, whole, values)
        else:
            by_parts = page.by_parts or page.ref.kind == SPRITE_PICTURE
            parts = parts_of(page, 0) if by_parts else None
            drawing = self._book.drawing(page, 0, parts.parts[0] if parts else None)
            image = drawing_image(drawing, picture_colours(values))
            image = image if parts else _cropped(image)
            _paint_fitted(painter, whole, image)
        painter.end()
        return QIcon(result)


def _paint_colours(painter: QPainter, area: QRect, values: list[int]) -> None:
    shown = values[:_MOST_COLOURS]
    for i, value in enumerate(shown):
        left, right = (area.width() * n // len(shown) for n in (i, i + 1))
        painter.fillRect(left, 8, right - left, area.height() - 16, QColor(*to_rgb(value)))


def _paint_fitted(painter: QPainter, area: QRect, image: QImage) -> None:
    """Small pictures keep sharp pixels, and large ones are made smaller smoothly."""
    longest = max(image.width(), image.height())
    if longest <= area.width():
        size = image.size() * (area.width() // longest)
    else:
        size = image.size().scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    target = QRect(area.topLeft(), size)
    target.moveCenter(area.center())
    painter.drawImage(target, image)
