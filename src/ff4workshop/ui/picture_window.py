"""The window for all graphics and colours of the game."""

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent, QImage, QMouseEvent
from PySide6.QtWidgets import QWidget

from ff4workshop.model.data_refs import (
    BACKDROP,
    DataRef,
)
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.links import PictureLinks
from ff4workshop.services.pictures.pages import Page
from ff4workshop.services.pictures.parts import Part, picture_of
from ff4workshop.services.use import Use
from ff4workshop.ui.picture_colouring import Colouring
from ff4workshop.ui.picture_exchange import PictureExchange, dropped_file
from ff4workshop.ui.picture_frame import PictureFrame
from ff4workshop.ui.picture_parts import PictureParts
from ff4workshop.ui.pixel_canvas import Look
from ff4workshop.ui.pixel_paint import drawing_image, picture_colours
from ff4workshop.ui.visits import Visits

_LIST_WAIT = 400
"""Milliseconds. Making small pictures would slow down drawing."""
Spot = tuple[DataRef, int, int | None]
"""A page, the way it is laid out, and the pose or tile that is open."""


class PictureWindow(PictureFrame):
    edited = Signal()
    show_use = Signal(object)

    def __init__(
        self, book: PictureBook, links: PictureLinks, parent: QWidget, shortcuts: list[QAction]
    ) -> None:
        super().__init__(book, parent)
        self.addActions(shortcuts)
        self._links = links
        self._shown: DataRef | None = None
        self.view_number = 0
        self._home: Use | None = None
        self._visits: Visits[Spot] = Visits()
        self._moving = self._typed = False
        self._looks: dict[tuple, Look] = {}
        self._look_of: tuple | None = None
        self.parts = PictureParts(self)
        self.colouring = Colouring(self)
        self.exchange = PictureExchange(self)
        self._later = QTimer(self, singleShot=True, interval=_LIST_WAIT)
        self._connect()
        self._use_settings()
        self.state.restore(self, [self.split])
        self.pictures.fill()

    def _connect(self) -> None:
        acts, tools, canvas, exchange = self.acts, self.tools, self.canvas, self.exchange
        self.pictures.chosen.connect(self._chosen)
        self.top.view_chosen.connect(self.choose_view)
        self.bar.zoom_chosen.connect(lambda z: canvas.zoom_to(z) if z else canvas.fit())
        canvas.zoom_changed.connect(self.bar.show_zoom)
        canvas.hovered.connect(self.parts.show_place)
        canvas.double_clicked.connect(self._open_part_at)
        self._later.timeout.connect(self._renew_list)
        self.preview.settings_changed.connect(self._keep_settings)
        tools.drawn.connect(self._drawn)
        tools.blocked.connect(self.say)
        tools.open_wanted.connect(self.parts.open_at)
        tools.copied.connect(exchange.copy)
        self.colours.restore_wanted.connect(lambda: self._do(
            lambda: self.book.restore_colours(self.page, self.colouring.palette)))  # fmt: skip
        self.part_bar.chosen.connect(self.choose_part)
        self.part_bar.own_wanted.connect(lambda: self._do(self.parts.own_copy))
        self.go.clicked.connect(lambda: self.show_use.emit(self._home))
        for action, work in (
            (acts.back, lambda: self._visit(-1)), (acts.forward, lambda: self._visit(1)),
            (acts.paste, exchange.paste), (acts.paste_numbers, lambda: exchange.paste(True)),
            (acts.export, exchange.export), (acts.import_, exchange.import_),
            (acts.outside, exchange.edit_outside), (acts.program, exchange.choose_program),
            (acts.restore, lambda: self._do(lambda: self.book.restore_picture(self.page))),
            (acts.restore_part, lambda: self._do(
                lambda: self.book.restore_picture(self.page, canvas.drawing.picture))),
        ):  # fmt: skip
            action.triggered.connect(lambda _=False, work=work: work())
        acts.one.triggered.connect(self._one_at_a_time)
        acts.grid.toggled.connect(self._set_grid)
        self._key(partial(canvas.step_zoom, 1), "Ctrl++", "Ctrl+=")
        self._key(partial(canvas.step_zoom, -1), "Ctrl+-")
        self._key(canvas.fit, "Ctrl+0")
        self._key(self.colours.only.click, "U")
        self._key(partial(self.colouring.step, -1), ",")
        self._key(partial(self.colouring.step, 1), ".")
        self._key(self.colouring.back_to_last, "X")
        for digit in range(10):
            self._key(partial(self.colouring.choose_in_row, digit), str(digit))

    def _key(self, work: Callable[[], None], *keys: str) -> None:
        action = QAction(self)
        action.setShortcuts(list(keys))
        action.triggered.connect(lambda: work() if self.page else None)
        self.addAction(action)

    def _use_settings(self) -> None:
        """Go on as the window was last time."""
        backs = [page for page in self.book.pages.values() if page.ref.kind == BACKDROP]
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

    # What is shown

    @property
    def ref(self) -> DataRef | None:
        return self._shown

    @property
    def page(self) -> Page | None:
        return self.book.pages.get(self._shown) if self._shown else None

    @property
    def part(self) -> Part | None:
        """The pose or tile that is open alone."""
        return self.parts.open

    @property
    def shown_name(self) -> str:
        """For files."""
        name = f"{self.page.name} {self.part.name}" if self.part else self.page.name
        return "".join(c if c.isalnum() or c in " -()" else " " for c in name).strip()

    def size_of(self, part: Part | None) -> tuple[int, int]:
        """In pixels. None is the whole picture."""
        picture = self.page.views[self.view_number].picture
        picture = picture_of(picture, part) if part else picture
        return picture.width, picture.height

    def show_one(
        self, ref: DataRef, number: int | None = None, view: str = "", part: str = ""
    ) -> None:
        """Show a page, and choose colours by the number that the game has for them.

        View and part are the names of a way to lay it out, and of a pose or tile.
        """
        self.pictures.show_one(ref)
        names = [each.name for each in self.page.views]
        if view in names:
            self.choose_view(names.index(view))
        if part:
            self.choose_part(self.parts.find(part))
        if number is not None:
            for which, colours in enumerate(self.page.colours):
                if colours.number == number:
                    self.colouring.choose_colours(which)
                    break

    def refresh(self) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        self.tools.cancel()
        self.thumbnails.forget()
        self.pictures.fill(self._shown)

    def _chosen(self) -> None:
        ref, new = self.pictures.ref, self.pictures.ref != self._shown
        self._shown = ref
        self.split.widget(1).setEnabled(ref is not None)
        self.split.widget(2).setVisible(ref is not None)
        if ref is None:
            self._look_of = None
            self._show_nothing()
            return
        page = self.page
        if new:
            self.view_number = page.start
            self.parts.forget()
            self.parts.number = 0 if page.by_parts else None
        self.view_number = min(self.view_number, max(len(page.views) - 1, 0))
        self.top.show_views([view.name for view in page.views], self.view_number)
        self._home = self._links.home_of(ref)
        self.go.setVisible(self._home is not None)
        self.go.setText(self._home.text if self._home else "")
        self.pages.setCurrentIndex(0 if page.views else 1)
        self.bar.setVisible(bool(page.views))
        self.preview.setVisible(self.parts.has_preview)
        self.colouring.show_page(new)
        self._show_picture()
        if new:
            # Typing in the search shows many pictures, but only the last one is worth keeping.
            typing = self.pictures.search.hasFocus()
            self._note_visit(same=typing and self._typed)
            self._typed = typing

    def _show_nothing(self) -> None:
        self.canvas.show_drawing(None, [])
        self.tools.load(None, [], lambda _: None, False, False)
        self.parts.forget()
        for action in (self.acts.one, self.acts.restore, self.acts.restore_part):
            action.setEnabled(False)
        self.part_bar.hide()
        self.place.setText("")
        self.sharing.setText("")

    def _show_picture(self, same: bool = False) -> None:
        """Same means that only the last stroke has changed it."""
        page = self.page
        if not page.views:
            self._look_of = None
            self._show_nothing()
            self.colouring.show_use()
            self.show_changed()
            return
        if self._look_of:
            self._looks[self._look_of] = self.canvas.look
        size = self.canvas.map_size() / self.canvas.zoom
        self.parts.load()
        key = self._shown, self.view_number, self.part is not None
        part, values = self.part, self.colouring.values
        whole = self.book.drawing(page, self.view_number)
        drawing = self.book.drawing(page, self.view_number, part) if part else whole
        self.canvas.blocks = self.parts.outlines()
        split, looking = self.parts.all is not None and part is None, self.parts.is_preview
        self.tools.by_tiles = self.parts.by_tiles
        self.tools.load(drawing, values, self.parts.region, split, same, looking)
        self.canvas.set_looking(looking)
        self.column.setEnabled(not looking)
        self.canvas.show_drawing(drawing, values)
        if not same:
            self.parts.show_place(None)
        self.parts.show(whole)
        resized = self.canvas.map_size() / self.canvas.zoom != size
        if key != self._look_of:
            self._look_of = key
            if key in self._looks:
                self.canvas.set_look(self._looks[key])
            elif self.canvas.fitted or resized:
                self.canvas.fit()
        elif self.canvas.fitted and resized:
            self.canvas.fit()
        self.sharing.setText(
            self.parts.hint() or self.book.sharing(page.ref, drawing.picture if part else None)
        )
        self.colouring.show_use()
        self.show_changed()

    def show_changed(self) -> None:
        """What can be restored."""
        changed = self.book.is_picture_changed(self._shown)
        self.acts.restore.setEnabled(changed)
        self.acts.restore_part.setVisible(self.part is not None)
        self.acts.restore_part.setEnabled(
            changed and self.part is not None
            and self.book.is_part_changed(self.canvas.drawing.picture)
        )  # fmt: skip
        self.top.restore.setEnabled(changed)
        self.colours.restore.setEnabled(self.book.are_colours_changed(self.colouring.palette))

    def say(self, text: str) -> None:
        """Something to know, until the next change."""
        self.sharing.setText(text)

    def _set_grid(self, on: bool) -> None:
        self.canvas.show_grid = on
        self.canvas.viewport().update()
        self._keep_settings()

    # Poses and tiles

    def choose_part(self, number: int | None) -> None:
        self.tools.cancel()
        self.parts.number = number
        self.parts.near = number if number is not None else self.parts.near
        self._show_picture()
        self._note_visit(same=True)
        self.canvas.setFocus()

    def _one_at_a_time(self, on: bool) -> None:
        self.choose_part((self.parts.near or 0) if on else None)

    def _open_part_at(self, x: int, y: int) -> None:
        part = self.parts.at(x, y)
        if part is not None and self.tools.may_open:
            self.choose_part(part)

    def choose_view(self, number: int) -> None:
        self.tools.cancel()
        if number != self.view_number:
            self.view_number = number
            self.parts.forget()
            self.top.show_views([view.name for view in self.page.views], number)
            self._show_picture()
            self._note_visit(same=True)

    # Going back and forward

    def _note_visit(self, same: bool = False) -> None:
        if not self._moving:
            self._visits.note((self._shown, self.view_number, self.parts.number), same)
        self._show_visits()

    def _show_visits(self) -> None:
        self.acts.back.setEnabled(self._visits.can_go(-1))
        self.acts.forward.setEnabled(self._visits.can_go(1))

    def start_here(self) -> None:
        """The window opened with this picture, so nothing comes before it."""
        self._visits = Visits()
        self._note_visit()

    def _visit(self, step: int) -> None:
        if not self._visits.can_go(step):
            return
        ref, view, part = self._visits.go(step)
        self._moving = True
        try:
            if ref in self.book.pages:
                self.pictures.show_one(ref)
                self.choose_view(min(view, max(len(self.page.views) - 1, 0)))
                self.choose_part(part)
        finally:
            self._moving = False
            self._show_visits()

    # Changing

    def _drawn(self, name: str, merge: object) -> None:
        if merge is None:
            self.book.session.end_merge()
        self.book.save(self.page, self.canvas.drawing, name, merge)
        self._show_picture(same=True)
        self.after_edit()

    def after_edit(self) -> None:
        self.pictures.show_changed()
        self.show_changed()
        self._later.start()
        self.edited.emit()

    def _renew_list(self) -> None:
        self.thumbnails.forget()
        self.pictures.renew_pictures()

    def take_over(self) -> None:
        """Show a change that was not drawn here."""
        self.refresh()
        self.edited.emit()

    def _do(self, work: Callable[[], object]) -> None:
        self.tools.cancel()
        if self.attempt(work):
            self.take_over()

    # The window

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if self.page and self.page.views and dropped_file(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        path = dropped_file(event.mimeData())
        event.acceptProposedAction()
        # Later, so that the other program does not wait for a question asked here.
        QTimer.singleShot(0, self, lambda: self.exchange.take_file(path))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        step = {Qt.MouseButton.BackButton: -1, Qt.MouseButton.ForwardButton: 1}.get(event.button())
        self._visit(step) if step else super().mousePressEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.canvas.setFocus()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.tools.cancel()
        self.exchange.outside.close()
        self.state.save(self, [self.split])
        event.accept()

    def reject(self) -> None:
        """Esc takes back what is going on, and never closes the window."""
        if not self.tools.escape() and self.part is not None:
            self.choose_part(None)
