"""Saving pictures as PNG files, and checking those that come back before taking them over."""

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPixmap, qAlpha, qRgb
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.drawing import Drawing
from ff4workshop.services.pictures.exchange import Image, Result, import_image
from ff4workshop.services.pictures.pages import Page, some_names
from ff4workshop.services.pictures.parts import Part
from ff4workshop.ui.kit import XL, L, M, mark, set_margins
from ff4workshop.ui.map_picture import indexed_image
from ff4workshop.ui.pixel_paint import picture_colours

_PREVIEW = 512


def write_png(path: Path, drawing: Drawing, values: Sequence[int]) -> None:
    """The file has the list of colours, so that other programs can keep to it."""
    picture = drawing.picture
    image = QImage(
        bytes(drawing.pixels), picture.width, picture.height, picture.width,
        QImage.Format.Format_Indexed8,
    )  # fmt: skip
    image.setColorTable(picture_colours(values))
    if not image.save(str(path), "PNG"):
        raise WorkshopError(f"{path.name} could not be written")


def read_image(path: Path) -> Image:
    loaded = QImage(str(path))
    if loaded.isNull():
        raise WorkshopError(f"{path.name} is not an image that FF4Workshop can read")
    return to_image(loaded)


def to_image(loaded: QImage) -> Image:
    numbers, table = b"", ()
    if loaded.format() == QImage.Format.Format_Indexed8:
        colours = loaded.colorTable()
        table = tuple((c >> 16 & 255, c >> 8 & 255, c & 255) for c in colours)
        numbers = _packed(loaded, 1)
        if any(qAlpha(colour) < 128 for colour in colours[1:]):
            numbers = b""  # Another program has put the see-through colour somewhere else.
    whole = loaded.convertToFormat(QImage.Format.Format_RGBA8888)
    return Image(whole.width(), whole.height(), _packed(whole, 4), numbers, table)


def _packed(image: QImage, size: int) -> bytes:
    """The bytes of an image without the gaps between its rows."""
    data, step, width = bytes(image.constBits()), image.bytesPerLine(), image.width() * size
    return b"".join(data[y * step : y * step + width] for y in range(image.height()))


def _colours_text(count: int) -> str:
    return "1 colour" if count == 1 else f"{count} colours"


def _pieces_text(count: int) -> str:
    return "1 piece" if count == 1 else f"{count} pieces"


def explain(result: Result, adapt: bool) -> list[str]:
    """What the user should know before taking an image over."""
    lines = []
    if adapt and result.new_colours:
        lines.append(f"{_colours_text(len(result.new_colours))} of the picture will change.")
    if result.squeezed:
        reason = "found no free place" if adapt else "are not in the picture"
        reason = reason if result.squeezed > 1 or adapt else "is not in the picture"
        lines.append(
            f"{_colours_text(result.squeezed)} of the image {reason}, so the nearest one is used."
        )
    if result.unlike:
        lines.append(
            f"{_pieces_text(result.unlike)} of 8 by 8 pixels can be seen at several places, but "
            "the image shows different things there. The first of them is used everywhere."
        )
    if result.foreign:
        lines.append(
            f"{_pieces_text(result.foreign)} cannot change, because the game takes them from "
            "somewhere else."
        )
    if result.is_empty:
        lines.append("The image looks like the picture that is already there.")
    return lines


class ImportDialog(QDialog):
    """Shows what an image will look like in the game."""

    def __init__(
        self, book: PictureBook, page: Page, view: int, which: int, image: Image,
        parent: QWidget, part: Part | None = None,
    ) -> None:  # fmt: skip
        """With a part, the image is only for that pose or tile."""
        super().__init__(parent)
        self.setWindowTitle("Import an image")
        self._part = part
        self._book, self._page, self._view, self._image = book, page, view, image
        self.colours = page.colours[which]
        self._values = book.colour_values(self.colours)
        self.result_: Result = self._try(False)
        self.preview = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.keep = QRadioButton("Use the nearest colours the picture has")
        self.adapt = QRadioButton("Change colours that the image does not use")
        self.keep.setChecked(True)
        self._ways = QButtonGroup(self)
        self._ways.addButton(self.keep)
        self._ways.addButton(self.adapt)
        self.sharing = mark(QLabel(wordWrap=True), role="hint")
        self.text = QLabel(wordWrap=True)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Import")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.adapt.toggled.connect(self._show)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.preview, 1)
        choice = set_margins(QVBoxLayout(), 0, M)
        missing = QLabel(f"The image has {_colours_text(self.result_.unknown)} that the picture "
                         f"does not have.", wordWrap=True)  # fmt: skip
        for widget in (missing, self.keep, self.adapt, self.sharing):
            choice.addWidget(widget)
            widget.setVisible(bool(self.result_.unknown))
        layout.addLayout(choice)
        layout.addWidget(self.text)
        layout.addWidget(self.buttons)
        self.setMinimumWidth(460)
        self._show()

    def _try(self, adapt: bool) -> Result:
        drawing = self._book.drawing(self._page, self._view, self._part)
        return import_image(drawing, self.colours, self._values, self._image, adapt=adapt)

    def _show(self) -> None:
        adapt = self.adapt.isChecked()
        self.result_ = result = self._try(adapt)
        values = [result.new_colours.get(i, value) for i, value in enumerate(self._values)]
        picture = result.drawing.picture
        table = picture_colours(values)
        shown = indexed_image(bytes(result.drawing.pixels), picture.width, picture.height, table)
        zoom = max(1, min(_PREVIEW // picture.width, _PREVIEW // 2 // picture.height, 12))
        back = QPixmap(shown.size() * zoom)
        back.fill(qRgb(43, 45, 49))
        self.preview.setPixmap(_drawn_on(back, shown))
        lines = explain(result, adapt)
        self.text.setText("\n\n".join(lines))
        self.text.setVisible(bool(lines))
        self.ok.setEnabled(not result.is_empty)
        others = self._book.also_coloured(self._page.ref, self.colours, result.new_colours)
        self.sharing.setText(f"This also changes the colours of {some_names(others)}.")
        self.sharing.setVisible(bool(others))
        self.adjustSize()

    def save(self) -> None:
        self._book.save_all(
            self._page, self.result_.drawing, self.colours, self.result_.new_colours,
            "Import a picture",
        )  # fmt: skip


def _drawn_on(back: QPixmap, image: QImage) -> QPixmap:
    painter = QPainter(back)
    painter.drawImage(back.rect(), image)
    painter.end()
    return back
