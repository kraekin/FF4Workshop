"""The window for all graphics and colours of the game."""

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.model.pictures import Colours
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.links import PictureLinks
from ff4workshop.services.pictures.pages import Page, some_names
from ff4workshop.services.use import Use
from ff4workshop.ui.colour_panel import ColourPanel
from ff4workshop.ui.fields import ElidedLabel
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.picture_files import ImportDialog, read_image, write_png
from ff4workshop.ui.picture_list import PictureList
from ff4workshop.ui.pixel_canvas import FILL, PENCIL, PICK, PixelCanvas

_TOOLS = (
    (PENCIL, "Pencil", "Draw with the chosen colour (B). The right button picks a colour", "B"),
    (FILL, "Fill", "Fill everything of one colour that is connected (F)", "F"),
    (PICK, "Pick", "Choose the colour you click (I)", "I"),
)
_PNG = "PNG image (*.png)"


class PictureWindow(QDialog):
    edited = Signal()
    show_use = Signal(object)

    def __init__(
        self, book: PictureBook, links: PictureLinks, parent: QWidget, shortcuts: list[QAction]
    ) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self._book, self._links = book, links
        self._state = WindowState("graphics")
        self._shown: DataRef | None = None
        self._which = 0
        self._home: Use | None = None
        self.setWindowTitle("Graphics and colours")
        self.addActions(shortcuts)
        self.pictures = PictureList(book)
        self.canvas = PixelCanvas()
        self.colours = ColourPanel()
        self.view = QComboBox(toolTip="How to lay out the pieces")
        self.zoom = QComboBox(toolTip="Zoom (Ctrl+wheel on the picture)")
        self.zoom.addItems([f"{zoom * 100}%" for zoom in self.canvas.zooms])
        self.sharing = mark(ElidedLabel(), role="hint")
        self.go = QPushButton("Show it", autoDefault=False)
        self.export = QPushButton("Export PNG...", autoDefault=False)
        self.import_ = QPushButton("Import PNG...", autoDefault=False)
        self.restore = QPushButton("Restore picture", autoDefault=False)
        self.restore.setToolTip("Draw everything on this page as in the original game")
        self._build()
        self._connect()
        self._state.restore(self, [self.split])
        self.pictures.fill()

    # Building

    def _build(self) -> None:
        middle = QWidget()
        column = set_margins(QVBoxLayout(middle), 0, M)
        column.setContentsMargins(M, 0, M, 0)
        self.bar = QWidget()
        self._build_bar(self.bar)
        column.addWidget(self.bar)
        nothing = mark(QLabel(
            "The game mixes these colours into pictures that are already there,\n"
            "so there is nothing to draw here. Change them on the right.",
            alignment=Qt.AlignmentFlag.AlignCenter,
        ), role="hint")  # fmt: skip
        self.pages = QStackedWidget()
        self.pages.addWidget(self.canvas)
        self.pages.addWidget(nothing)
        column.addWidget(self.pages, 1)
        column.addWidget(self.sharing)
        right = QScrollArea(widgetResizable=True)
        right.setFrameShape(right.Shape.NoFrame)
        right.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right.setWidget(self.colours)
        right.setMinimumWidth(300)
        self.pictures.setMinimumWidth(180)
        middle.setMinimumWidth(540)
        self.split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        for widget in (self.pictures, middle, right):
            self.split.addWidget(widget)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([230, 640, 310])
        buttons = set_margins(QHBoxLayout(), 0, M)
        for button in (self.go, self.export, self.import_):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.restore)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split, 1)
        layout.addLayout(buttons)
        self.setMinimumSize(1100, 560)
        self.resize(1240, 780)

    def _build_bar(self, holder: QWidget) -> None:
        row, bar, right = set_margins(QHBoxLayout(holder), 0, M), QToolBar(), QToolBar()
        self.tools = QActionGroup(self)
        for tool, name, tip, key in _TOOLS:
            action = QAction(name, self, checkable=True, checked=tool == PENCIL, toolTip=tip)
            action.setShortcut(key)
            action.triggered.connect(lambda _, tool=tool: self._use_tool(tool))
            self.tools.addAction(action)
            bar.addAction(action)
        self.grid = QAction("Grid", self, checkable=True, checked=True)
        self.grid.setToolTip("Lines around the pieces of 8 by 8 pixels (G)")
        self.grid.setShortcut("G")
        self.grid.toggled.connect(self._set_grid)
        right.addAction(self.grid)
        self.view.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for widget in (bar, self.view):
            row.addWidget(widget)
        row.addStretch(1)
        for widget in (right, self.zoom):
            row.addWidget(widget)
        for part in (bar, right):
            part.setMinimumWidth(part.sizeHint().width())
        for key, step in ((QKeySequence.StandardKey.ZoomIn, 1),
                          (QKeySequence.StandardKey.ZoomOut, -1)):  # fmt: skip
            action = QAction(self)
            action.setShortcut(key)
            action.triggered.connect(lambda _, step=step: self.canvas.step_zoom(step))
            self.addAction(action)

    def _connect(self) -> None:
        self.pictures.chosen.connect(self._chosen)
        self.view.activated.connect(lambda: self._show_picture(fit=True))
        self.zoom.activated.connect(lambda i: self.canvas.set_zoom(self.canvas.zooms[i]))
        self.canvas.zoom_changed.connect(
            lambda zoom: self.zoom.setCurrentIndex(self.canvas.zooms.index(zoom))
        )
        self.canvas.drawn.connect(self._drawn)
        self.canvas.picked.connect(self._picked)
        self.canvas.blocked.connect(self._explain_blocked)
        self.canvas.hovered.connect(self._hovered)
        self.colours.colours_chosen.connect(self._choose_colours)
        self.colours.chosen.connect(self._choose_colour)
        self.colours.edited.connect(self._edit_colour)
        self.colours.edit_finished.connect(self._book.session.end_merge)
        self.colours.restore_wanted.connect(
            lambda: self._do(lambda: self._book.restore_colours(self.page, self._palette))
        )
        self.go.clicked.connect(lambda: self.show_use.emit(self._home))
        self.export.clicked.connect(self._export)
        self.import_.clicked.connect(self._import)
        self.restore.clicked.connect(
            lambda: self._do(lambda: self._book.restore_picture(self.page))
        )

    # Showing

    @property
    def ref(self) -> DataRef | None:
        return self._shown

    @property
    def page(self) -> Page | None:
        return self._book.pages.get(self._shown) if self._shown else None

    @property
    def _palette(self) -> Colours:
        return self.page.colours[self._which]

    def show_one(self, ref: DataRef, number: int | None = None) -> None:
        """Show a page, and choose colours by the number that the game has for them."""
        self.pictures.show_one(ref)
        if number is not None:
            for which, colours in enumerate(self.page.colours):
                if colours.number == number:
                    self._choose_colours(which)
                    break

    def refresh(self) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        self.canvas.cancel()
        self.pictures.fill(self._shown)

    def _chosen(self) -> None:
        ref = self.pictures.ref
        new = ref != self._shown
        self._shown = ref
        self.split.widget(1).setEnabled(ref is not None)
        self.split.widget(2).setVisible(ref is not None)
        for button in (self.go, self.export, self.import_, self.restore):
            button.setEnabled(ref is not None)
        if ref is None:
            self.canvas.show_drawing(None, [])
            self.sharing.setText("")
            return
        page = self.page
        if new:
            self._which = 0
        self._which = min(self._which, len(page.colours) - 1)
        names = [view.name for view in page.views]
        if new or names != [self.view.itemText(i) for i in range(self.view.count())]:
            with QSignalBlocker(self.view):
                self.view.clear()
                self.view.addItems(names)
        self.view.setEnabled(len(names) > 1)
        self._home = self._links.home_of(ref)
        self.go.setVisible(self._home is not None)
        self.go.setText(self._home.text if self._home else "")
        has_picture = bool(names)
        self.pages.setCurrentIndex(0 if has_picture else 1)
        self.bar.setVisible(has_picture)
        for button in (self.export, self.import_, self.restore):
            button.setVisible(has_picture)
        self._load_colours()
        self._show_picture(fit=new)
        if new:
            self._pick_number(self._book.first_colour(page, self._palette))

    def _show_picture(self, fit: bool = False) -> None:
        page = self.page
        if page.views:
            drawing = self._book.drawing(page, max(self.view.currentIndex(), 0))
            self.canvas.show_drawing(drawing, self._book.colour_values(self._palette))
            if fit:
                self.canvas.fit()
        else:
            self.canvas.show_drawing(None, [])
        self.sharing.setText(self._book.sharing(page.ref))
        self._show_changed()

    def _show_changed(self) -> None:
        self.restore.setEnabled(self._book.is_picture_changed(self._shown))
        self.colours.restore.setEnabled(self._book.are_colours_changed(self._palette))

    def _load_colours(self) -> None:
        page, colours = self.page, self._palette
        shown, clear = page.row_size, set()
        if page.views:
            picture = page.views[0].picture
            shown = min(shown, picture.form.colours)
            clear = {
                row * page.row_size
                for row in range(len(colours.places) // page.row_size)
                if picture.is_clear(row, 0)
            }
        self.colours.load(
            [one.name for one in page.colours], self._which, colours,
            self._book.colour_values(colours), page.row_size, shown, clear,
        )  # fmt: skip
        self._show_colour_sharing()

    def _show_colour_sharing(self) -> None:
        names = self._book.also_coloured(self._shown, self._palette, [self.colours.number])
        self.colours.show_sharing(
            f"Changing this colour also changes: {some_names(names)}." if names else ""
        )

    def _set_grid(self, on: bool) -> None:
        self.canvas.show_grid = on
        self.canvas.viewport().update()

    # Colours

    def _use_tool(self, tool: int) -> None:
        self.canvas.tool = tool

    def _choose_colours(self, which: int) -> None:
        self._which = which
        self._load_colours()
        self.canvas.show_colours(self._book.colour_values(self._palette))
        self._show_changed()

    def _choose_colour(self, number: int) -> None:
        self._book.session.end_merge()
        self.canvas.colour = number % self.page.row_size
        self._show_colour_sharing()

    def _picked(self, row: int, colour: int) -> None:
        self._pick_number(row * self.page.row_size + colour)

    def _pick_number(self, number: int) -> None:
        self.colours.show_colour(number)
        self._choose_colour(number)

    def _hovered(self, at: object) -> None:
        """Pieces keep to one row of colours, so show the one that a pencil would use here."""
        row = self.canvas.drawing.row_at(*at) if at else None
        if row is not None and self.canvas.tool != PICK:
            number = row * self.page.row_size + self.canvas.colour
            if number != self.colours.number:
                self._pick_number(number)

    def _edit_colour(self, number: int, value: int) -> None:
        page, colours = self.page, self._palette
        self._book.set_colours(page, colours, {number: value}, ("colour", colours.places[number]))
        self._load_colours()
        self.canvas.show_colours(self._book.colour_values(colours))
        self._after_edit()

    # Changing

    def _drawn(self) -> None:
        self._book.save(self.page, self.canvas.drawing)
        self._show_picture()
        self._after_edit()

    def _after_edit(self) -> None:
        self.pictures.show_changed()
        self._show_changed()
        self.edited.emit()

    def _do(self, work) -> bool:
        try:
            work()
        except (WorkshopError, OSError) as error:
            box = QMessageBox(
                QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.", parent=self
            )
            box.setInformativeText(f"{error}.")
            box.exec()
            return False
        self.refresh()
        self.edited.emit()
        return True

    def _explain_blocked(self) -> None:
        self.sharing.setText("The game takes this piece from somewhere else, so it stays.")

    # Files

    def _suggested(self) -> str:
        name = "".join(c if c.isalnum() or c in " -()" else " " for c in self.page.name)
        return str(Path(self._state.value("folder", str(Path.home()), str)) / f"{name.strip()}.png")

    def _export(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, "Export PNG", self._suggested(), _PNG)
        if name:
            path = Path(name)
            path = path if path.suffix else path.with_suffix(".png")
            self._state.set_value("folder", str(path.parent))
            values = self._book.colour_values(self._palette)
            self._do(lambda: write_png(path, self.canvas.drawing, values))

    def _import(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Import PNG", self._suggested(), _PNG)
        if name:
            self._state.set_value("folder", str(Path(name).parent))
            self._do(lambda: self.import_file(Path(name)))

    def import_file(self, path: Path) -> None:
        dialog = ImportDialog(
            self._book, self.page, self.view.currentIndex(), self._which, read_image(path), self
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            dialog.save()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._state.save(self, [self.split])
        event.accept()

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()
