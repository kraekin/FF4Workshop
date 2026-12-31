"""The colours of the graphics window: which ones are shown and chosen, and changing them."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject

from ff4workshop.model.pictures import Colours
from ff4workshop.services.pictures.pages import some_names
from ff4workshop.ui.colour_adjust import AdjustDialog

if TYPE_CHECKING:
    from ff4workshop.ui.picture_window import PictureWindow


class Colouring(QObject):
    def __init__(self, window: "PictureWindow") -> None:
        super().__init__(window)
        self._window, self._book, self._panel = window, window.book, window.colours
        self._canvas, self._tools = window.canvas, window.tools
        self._shown: Colours | None = None
        self.number, self._last_number = 1, 1
        panel = self._panel
        panel.colours_chosen.connect(self.choose_colours)
        panel.chosen.connect(self._choose)
        panel.edited.connect(self._edit)
        panel.edited_many.connect(self._edit_many)
        panel.edit_finished.connect(self._book.session.end_merge)
        panel.adjust_wanted.connect(self._adjust)
        panel.only_wanted.connect(self._show_use)
        self._tools.picked.connect(lambda row, colour: self.pick(row * self._row_size + colour))
        self._tools.row_used.connect(self._use_row)

    @property
    def _row_size(self) -> int:
        return self._window.page.row_size

    @property
    def which(self) -> int:
        """The place in the page's list of the colours that are shown.

        The list changes its order when maps get other colours, so the place is not enough.
        """
        shown = self._shown
        for i, one in enumerate(self._window.page.colours):
            if shown and (one.number, one.places) == (shown.number, shown.places):
                return i
        return 0

    @property
    def palette(self) -> Colours:
        return self._window.page.colours[self.which]

    @property
    def values(self) -> list[int]:
        """The colours that the picture is shown with."""
        return self._book.colour_values(self.palette)

    # Showing

    def show_page(self, new: bool) -> None:
        """Show the colours of the page that is open."""
        if new:
            self._shown = None
        self._shown = self.palette
        self.load()
        if new:
            self.pick(self._book.first_colour(self._window.page, self.palette))
            self._last_number = self.number

    def load(self) -> None:
        page, colours = self._window.page, self.palette
        shown, clear = page.row_size, set()
        if page.views:
            picture = page.views[0].picture
            shown = min(shown, picture.form.colours)
            clear = {
                row * page.row_size
                for row in range(len(colours.places) // page.row_size)
                if picture.is_clear(row, 0)
            }
        self._panel.load(
            [one.name for one in page.colours], self.which, colours, self.values,
            page.row_size, shown, clear,
        )  # fmt: skip
        many = self._book.many_values(page.colours)
        one_row = page.row_size * 2 > len(colours.places)
        self._panel.show_strips(
            [values[:shown] if one_row else self._some(values) for values in many]
        )
        self._show_sharing()

    def _some(self, values: list[int]) -> list[int]:
        """Some colours of each row, as a taste of a large set."""
        size = self._row_size
        return [values[i] for i in range(size, len(values), size // 4 or 1) if i % size][:16]

    def _show_sharing(self) -> None:
        names = self._book.also_coloured(self._window.ref, self.palette, [self._panel.number])
        self._panel.show_sharing(
            f"Changing this colour also changes: {some_names(names)}." if names else ""
        )

    def show_use(self) -> None:
        """How much of the picture has the chosen colour, and where if the user wants to see."""
        panel, drawing = self._panel, self._canvas.drawing
        panel.only.setVisible(drawing is not None)
        if drawing is None:
            return
        row, colour = divmod(self.number, self._row_size)
        number = 0 if drawing.picture.is_clear(row, colour) else self.number
        count = drawing.pixels.count(number)
        panel.only.setText(f"Show where it is used ({count} pixel{'s' * (count != 1)})")
        self._canvas.show_only(number if panel.only.isChecked() else None)

    def _show_use(self) -> None:
        self.show_use()

    def mark_row(self, row: int | None) -> None:
        self._panel.swatches.mark_row(row)

    # Choosing

    def choose_colours(self, which: int) -> None:
        self._shown = self._window.page.colours[which]
        self.load()
        self._refresh_values()
        self._window.show_changed()

    def _refresh_values(self) -> None:
        self._canvas.show_colours(self.values)
        self._tools.use_colours(self.values)
        self.show_use()

    def _choose(self, number: int) -> None:
        self._book.session.end_merge()
        if number != self.number:
            self.number, self._last_number = number, self.number
        self._tools.row, self._tools.colour = divmod(number, self._row_size)
        self._show_sharing()
        self.show_use()

    def pick(self, number: int) -> None:
        self._panel.show_colour(number)
        self._choose(self._panel.number)

    def _use_row(self, row: int) -> None:
        """A piece keeps to its row of colours, so show the colour that is really drawn with."""
        size, before = self._row_size, self.number // self._row_size
        if row != before:
            self._window.tile_work.jumped = True
            last_row, last = divmod(self._last_number, size)
            self.pick(row * size + self._tools.colour)
            # The last colour is still another one than this.
            self._last_number = (row if last_row == before else last_row) * size + last

    def step(self, step: int) -> None:
        """The next colour of the row."""
        row, colour = divmod(self.number, self._row_size)
        self.pick(row * self._row_size + (colour + step) % self._panel.swatches.shown)

    def choose_in_row(self, colour: int) -> None:
        if colour < self._panel.swatches.shown:
            self.pick(self.number // self._row_size * self._row_size + colour)

    def back_to_last(self) -> None:
        self.pick(self._last_number)

    # Changing

    def _edit(self, number: int, value: int) -> None:
        merge = "colour", self.palette.places[number]
        self._change(lambda: self._book.set_colours(
            self._window.page, self.palette, {number: value}, merge))  # fmt: skip

    def _edit_many(self, name: str, new: dict[int, int]) -> None:
        self._change(lambda: self._book.set_colours(
            self._window.page, self.palette, new, name=name))  # fmt: skip

    def _change(self, work: Callable[[], None]) -> None:
        self._tools.cancel()
        work()
        self.load()
        self._refresh_values()
        self._window.after_edit()

    def _adjust(self) -> None:
        values, places = self.values, self.palette.places
        clear = self._panel.clear
        usable = [n for n, at in enumerate(places) if at is not None and n not in clear]
        chosen = [n for n in self._panel.swatches.numbers if n in usable]
        dialog = AdjustDialog(values, chosen, usable, self._window)
        dialog.preview.connect(
            lambda new: self._canvas.show_colours([new.get(n, v) for n, v in enumerate(values)])
        )
        if dialog.exec() == AdjustDialog.DialogCode.Accepted:
            self._edit_many("Adjust colours", dialog.new_values)
        else:
            self._canvas.show_colours(values)
