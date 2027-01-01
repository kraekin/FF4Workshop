"""How the graphics window is put together. What its parts do is in picture_window.py."""

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import BACKDROP, DataRef
from ff4workshop.rom.graphics import FIRST_BACKDROP
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.ui.colour_panel import ColourPanel
from ff4workshop.ui.fields import ElidedLabel
from ff4workshop.ui.kit import XL, L, M, S, WindowState, mark, set_margins
from ff4workshop.ui.part_bar import PartBar
from ff4workshop.ui.picture_bar import PictureActions, ToolBar, ToolColumn, TopBar
from ff4workshop.ui.picture_list import PictureList
from ff4workshop.ui.picture_preview import PicturePreview
from ff4workshop.ui.pixel_canvas import PixelCanvas
from ff4workshop.ui.pixel_paint import drawing_image, picture_colours
from ff4workshop.ui.pixel_tools import PixelTools
from ff4workshop.ui.thumbnails import SIZE, Thumbnails

_BESIDES_PREVIEW = 660
"""How much of the window's height the colours below the preview need."""
_NO_PICTURE = (
    "The game mixes these colours into pictures that are already there,\n"
    "so there is nothing to draw here. Change them on the right."
)


class PictureFrame(QDialog):
    def __init__(self, book: PictureBook, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setWindowTitle("Graphics and colours")
        self.setAcceptDrops(True)
        self.book = book
        self.state = WindowState("graphics")
        self.thumbnails = Thumbnails(book)
        self.pictures = PictureList(book, self.thumbnails, SIZE)
        self.canvas = PixelCanvas()
        self.tools = PixelTools(self.canvas)
        self.acts = PictureActions(self)
        self.column = ToolColumn(self.tools, self)
        self.top = TopBar(self.acts)
        self.bar = ToolBar(self.tools, self.acts, self.canvas.zooms)
        self.part_bar = PartBar()
        self.preview = PicturePreview()
        self.colours = ColourPanel()
        self.place = mark(QLabel(), role="hint")
        self.sharing = mark(ElidedLabel(), role="hint")
        self.go = QPushButton("Show it", autoDefault=False)
        self.split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        left = QWidget()
        left.setMinimumWidth(190)
        self.left = set_margins(QVBoxLayout(left), 0, M)
        self.left.addWidget(self.pictures, 1)
        for widget in (left, self._middle(), self._right()):
            self.split.addWidget(widget)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([230, 720, 310])
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split, 1)
        self.setMinimumSize(1230, 640)
        self.resize(1300, 860)

    def _middle(self) -> QWidget:
        middle, picture = QWidget(), QWidget()
        row = set_margins(QHBoxLayout(picture), 0, S)
        row.addWidget(self.column, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.canvas, 1)
        nothing = mark(QLabel(_NO_PICTURE, alignment=Qt.AlignmentFlag.AlignCenter), role="hint")
        self.pages = QStackedWidget()
        self.pages.addWidget(picture)
        self.pages.addWidget(nothing)
        status = set_margins(QHBoxLayout(), 0, L)
        status.addWidget(self.place)
        status.addWidget(self.sharing, 1)
        status.addWidget(self.go)
        column = set_margins(QVBoxLayout(middle), 0, M)
        column.setContentsMargins(M, 0, M, 0)
        column.addWidget(self.top)
        column.addWidget(self.bar)
        column.addWidget(self.pages, 1)
        column.addWidget(self.part_bar)
        column.addLayout(status)
        middle.setMinimumWidth(670)
        return middle

    def _right(self) -> QWidget:
        inside = QWidget()
        both = set_margins(QVBoxLayout(inside), 0, L)
        both.addWidget(self.preview)
        both.addWidget(self.colours, 1)
        right = QScrollArea(widgetResizable=True)
        right.setFrameShape(right.Shape.NoFrame)
        right.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right.setWidget(inside)
        right.setMinimumWidth(300)
        return right

    def _use_settings(self) -> None:
        """Go on as the window was last time."""
        backs = [
            page for page in self.book.pages.values()
            if page.ref.kind == BACKDROP and page.ref.index < FIRST_BACKDROP
        ]  # fmt: skip
        images = [partial(self._backdrop, page.ref) for page in backs]
        self.preview.set_backs([page.name for page in backs], images)
        self.preview.use(self.state.value("size", 1, int), self.state.value("behind", 1, int))
        self.acts.grid.setChecked(self.state.value("grid", True, bool))
        self._set_grid(self.acts.grid.isChecked())

    def _keep_settings(self) -> None:
        self.state.set_value("size", self.preview.size_.currentIndex())
        self.state.set_value("behind", self.preview.back.currentIndex())
        self.state.set_value("grid", self.canvas.show_grid)

    def _backdrop(self, ref: DataRef) -> QImage:
        page = self.book.pages[ref]
        values = self.book.colour_values(page.colours[0])
        return drawing_image(self.book.drawing(page, 0), picture_colours(values))

    def _set_grid(self, on: bool) -> None:
        self.canvas.show_grid = on
        self.canvas.viewport().update()
        self._keep_settings()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.preview.use_height(self.height() - _BESIDES_PREVIEW)

    def attempt(self, work: Callable[[], object]) -> bool:
        try:
            work()
        except (WorkshopError, OSError) as error:
            box = QMessageBox(
                QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.", parent=self
            )
            box.setInformativeText(f"{error}.")
            box.exec()
            return False
        return True
