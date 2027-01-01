"""The colours of a picture: choosing one to draw with, and changing one or many."""

from collections.abc import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.model.pictures import Colours
from ff4workshop.services.pictures.colour_tools import blend, code, from_code
from ff4workshop.ui.colour_mixer import ColourMixer
from ff4workshop.ui.fields import SearchCombo
from ff4workshop.ui.kit import L, M, mark, set_margins
from ff4workshop.ui.swatches import STRIP, Swatches, strip_icon


class ColourPanel(QWidget):
    colours_chosen = Signal(int)
    """The place in the list of the colours to show the picture with."""
    chosen = Signal(int)
    """The number of a colour."""
    edited = Signal(int, int)
    """The number of a colour, and its new value."""
    edited_many = Signal(str, object)
    """What was done, and the new values by number."""
    edit_finished = Signal()
    adjust_wanted = Signal()
    only_wanted = Signal(bool)
    """Whether to show where the chosen colour is used."""
    restore_wanted = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._colours: Colours | None = None
        self._values: list[int] = []
        self.clear: set[int] = set()
        self._strips: list[Sequence[int]] = []
        self._names: list[str] = []
        self._strips_of = self._names
        self.which = SearchCombo()
        self.swatches = Swatches()
        self.mixer = ColourMixer()
        self.blend = QPushButton("Blend", autoDefault=False)
        self.swap = QPushButton("Swap", autoDefault=False)
        self.adjust = QPushButton("Adjust...", autoDefault=False)
        self.adjust.setToolTip("Change the hue, strength and brightness of many colours")
        self.only = QCheckBox("Show where it is used")
        self.only.setToolTip("Dim everything that has another colour (U)")
        self.note = mark(QLabel(wordWrap=True), role="hint")
        self.sharing = mark(QLabel(wordWrap=True), role="hint")
        self.restore = QPushButton("Restore colours", autoDefault=False)
        self.restore.setToolTip("Give these colours the values of the original game")
        self._build()
        self._connect()

    def _build(self) -> None:
        self.which.setToolTip(
            "The colours to show the picture in. The first ones are those the game uses for it."
        )
        buttons = set_margins(QHBoxLayout(), 0, M)
        for button in (self.blend, self.swap, self.adjust):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout = set_margins(QVBoxLayout(self), 0, L)
        self._choice = set_margins(QVBoxLayout(), 0, M)
        self._choice.addWidget(self.which)
        layout.addLayout(self._choice)
        layout.addWidget(self.swatches)
        layout.addWidget(self.mixer)
        layout.addLayout(buttons)
        layout.addWidget(self.only)
        layout.addWidget(self.note)
        layout.addWidget(self.sharing)
        layout.addWidget(self.restore, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)

    def add_below_choice(self, widget: QWidget) -> None:
        """Something to do with the whole set of colours that is shown."""
        self._choice.addWidget(widget)

    def _connect(self) -> None:
        self.which.activated.connect(self._which_chosen)
        self.swatches.chosen.connect(self._choose)
        self.swatches.several.connect(self._show_buttons)
        self.swatches.copy_wanted.connect(self.copy)
        self.swatches.paste_wanted.connect(self.paste)
        self.mixer.edited.connect(lambda value: self.edited.emit(self.number, value))
        self.mixer.finished.connect(self.edit_finished)
        self.blend.clicked.connect(
            lambda: self.edited_many.emit("Blend colours", blend(self._now, self._usable))
        )
        self.swap.clicked.connect(self._swap)
        self.adjust.clicked.connect(self.adjust_wanted)
        self.only.toggled.connect(self.only_wanted)
        self.restore.clicked.connect(self.restore_wanted)

    @property
    def number(self) -> int:
        return self.swatches.number

    @property
    def _now(self) -> dict[int, int]:
        return dict(enumerate(self._values))

    @property
    def _usable(self) -> list[int]:
        """The chosen colours that can change."""
        return [n for n in self.swatches.numbers if self._can_change(n)]

    def _can_change(self, number: int) -> bool:
        return number not in self.clear and self._colours.places[number] is not None

    # Showing

    def load(
        self, names: list[str], which: int, colours: Colours, values: list[int], row_size: int,
        shown: int, clear: set[int],
    ) -> None:  # fmt: skip
        """Shown is how many colours of each row the pieces can use. Clear are see-through."""
        if names != self._names:
            self._names = names
        self.which.set_names(names)
        self.which.show_value(which)
        self.which.setVisible(len(names) > 1)
        self._colours, self._values = colours, values
        self.clear = clear
        locked = {i for i, at in enumerate(colours.places) if at is None}
        self.swatches.load(values, row_size, shown, self.clear, locked, colours.notes)
        self._show_number()

    def show_strips(self, strips: list[Sequence[int]]) -> None:
        """Show the colours of every set in the list."""
        old = dict(enumerate(self._strips)) if self._strips_of is self._names else {}
        self._strips, self._strips_of = strips, self._names
        new = {i: strip for i, strip in enumerate(strips) if strip != old.get(i)}
        self.which.set_icons(
            {i: strip_icon(list(map(to_rgb, strip))) for i, strip in new.items()}, STRIP
        )

    def show_colour(self, number: int) -> None:
        """Choose a colour, and show what it is mixed from."""
        self.swatches.show_chosen(number)
        self._show_number()

    def _show_number(self) -> None:
        number = min(self.number, len(self._values) - 1)
        locked, clear = self._colours.places[number] is None, number in self.clear
        self.mixer.show_value(self._values[number], not locked and not clear)
        note = self._colours.notes.get(number, "")
        if clear:
            note = "This one is see-through. Drawing with it makes a hole"
        elif locked and not note:
            note = "The game never loads this colour"
        self.note.setText(f"{note}." if note else "")
        self.note.setVisible(bool(note))
        self._show_buttons()

    def _show_buttons(self) -> None:
        count = len(self._usable)
        more = "Drag over several colours first, or hold Shift and click"
        self.blend.setEnabled(count > 2)
        self.blend.setToolTip(
            "Even steps from the first of the chosen colours to the last one" if count > 2 else more
        )
        self.swap.setEnabled(count == 2)
        self.swap.setToolTip(
            "Let the two chosen colours change places" if count == 2
            else "Choose two colours next to each other first: drag, or hold Shift and click"
        )  # fmt: skip

    def show_sharing(self, text: str) -> None:
        self.sharing.setText(text)
        self.sharing.setVisible(bool(text))

    # Changing

    def _which_chosen(self) -> None:
        if self.which.currentData() is not None:
            self.colours_chosen.emit(self.which.currentData())

    def _choose(self, number: int) -> None:
        self.show_colour(number)
        self.chosen.emit(number)

    def _swap(self) -> None:
        first, last = self._usable
        new = {first: self._values[last], last: self._values[first]}
        self.edited_many.emit("Swap colours", new)

    def copy(self) -> None:
        """As codes, so that they can go into other programs too."""
        codes = [code(self._values[n]) for n in self.swatches.numbers]
        QGuiApplication.clipboard().setText(" ".join(codes))

    def paste(self) -> None:
        """Put copied colours at the chosen one and those after it."""
        found = [from_code(word) for word in QGuiApplication.clipboard().text().split()]
        if not found or None in found:
            return
        swatches, first = self.swatches, self.swatches.numbers[0]
        places = [
            n for n in range(first, len(self._values)) if n % swatches.row_size < swatches.shown
        ]
        new = {n: v for n, v in zip(places, found, strict=False) if self._can_change(n)}
        self.edited_many.emit("Paste colours", new)
