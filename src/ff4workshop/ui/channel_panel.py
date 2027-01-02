"""The settings and commands of one channel: instrument, volume, tempo and so on."""

from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.codecs.song import AGAIN, INSTRUMENT, LONGEST, Change, Channel
from ff4workshop.services.data.forms import CHECK, NUMBER, Entry
from ff4workshop.services.sound.changes import Kind, Words, clock_text, kinds
from ff4workshop.services.sound.score import (
    SHORTEST,
    add_change,
    latest_again,
    move_again,
    put_change,
    real_time,
    remove_change,
    set_again,
    set_length,
)
from ff4workshop.ui.entry_fields import EntryForm
from ff4workshop.ui.kit import COLORS, M, mark, set_margins

_LABELS = 90
_TICKS = " ticks"
_TIP = "48 ticks are a quarter note"


class ChannelPanel(QWidget):
    edited = Signal(object, str, object)
    """The channel as it should be, a name for undo, and a mark for changes that belong together."""
    chosen = Signal(object)
    """The place of the chosen command, or None."""

    def __init__(self, *buttons: QPushButton) -> None:
        super().__init__()
        self._buttons = buttons
        self._channel: Channel | None = None
        self._words: Words | None = None
        self._beats = 4
        self._cursor = 0
        self._next: int | None = None
        self._turn = 0
        """Another one for each time that a command is chosen, so that undo tells them apart."""
        self._song = True
        self.title = mark(QLabel(), role="heading")
        self.form = EntryForm(_LABELS)
        self.list = QListWidget(uniformItemSizes=True)
        self.list.setMinimumHeight(100)
        self.add = QPushButton("Add", autoDefault=False)
        self.add.setToolTip("Add a command at the mark in the piano roll")
        self.menu = QMenu(self.add)
        self.add.setMenu(self.menu)
        self.remove = QPushButton("Remove", autoDefault=False)
        self.remove.setToolTip("Remove the chosen command (Del)")
        self.values = EntryForm(_LABELS)
        self._build()

    def _build(self) -> None:
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.add, 1)
        buttons.addWidget(self.remove, 1)
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addWidget(self.title)
        first = set_margins(QHBoxLayout(), 0, M)
        for button in self._buttons:
            first.addWidget(button, 1)
        column.addLayout(first)
        column.addWidget(self.form)
        column.addWidget(mark(QLabel("Commands"), role="heading"))
        column.addWidget(self.list, 1)
        column.addLayout(buttons)
        column.addWidget(self.values)
        self.list.currentRowChanged.connect(self._choose)
        self.remove.clicked.connect(self._remove)
        delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.list)
        delete.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete.activated.connect(self.remove.click)
        self.form.wanted.connect(lambda work: work())
        self.values.wanted.connect(lambda work: work())
        self._fill_menu(song=True)

    def _fill_menu(self, *, song: bool) -> None:
        self.menu.clear()
        groups: dict[str, QMenu] = {}
        for kind in kinds(song=song):
            if kind.group not in groups:
                groups[kind.group] = self.menu.addMenu(kind.group)
                groups[kind.group].setToolTipsVisible(True)
            action = groups[kind.group].addAction(kind.name)
            action.setToolTip(kind.tip)
            action.triggered.connect(lambda _=False, k=kind: self.add_kind(k))

    @property
    def at(self) -> int | None:
        row = self.list.currentRow()
        return row if row >= 0 else None

    # Showing

    def load(self, title: str, channel: Channel | None, words: Words, *, song: bool, beats: int,
             new: bool) -> None:  # fmt: skip
        """Show a channel. The chosen command stays, unless a change has moved it."""
        place = None if new else self.at
        if self._next is not None:
            place, self._next = self._next, None
        if song != self._song:
            self._song = song
            self._fill_menu(song=song)
        self._channel, self._words, self._beats = channel, words, beats
        self.title.setText(title)
        with QSignalBlocker(self.list):
            self.list.clear()
            for change in channel.changes if channel else ():
                text = f"{clock_text(change.at, beats)}   {words.text(change)}"
                item = QListWidgetItem(text, self.list)
                item.setToolTip(f"{text}\nMeasure and beat, and what changes there")
                if change.code == AGAIN:
                    item.setForeground(QColor(COLORS["text_dim"]))
            count = self.list.count()
            if place is not None and count:
                self.list.setCurrentRow(min(place, count - 1))
        self._show()
        self.chosen.emit(self.at)

    def set_cursor(self, tick: int) -> None:
        self._cursor = tick

    def choose(self, place: int | None) -> None:
        self._turn += 1
        with QSignalBlocker(self.list):
            self.list.setCurrentRow(-1 if place is None else place)
        if place is not None:
            self.list.scrollToItem(self.list.item(place))
        self._show()

    def _choose(self, row: int) -> None:
        self._turn += 1
        self._show()
        self.chosen.emit(self.at)

    def _show(self) -> None:
        channel = self._channel
        there = self.at is not None and channel is not None
        self.add.setEnabled(channel is not None)
        self.remove.setEnabled(there)
        self.form.show_entries(self._settings() if channel else [])
        self.values.show_entries(self._entries(self.at) if there else [])

    # The channel

    def _settings(self) -> list[Entry]:
        channel = self._channel

        def put(new: Channel, name: str) -> None:
            self.edited.emit(new, name, name)

        entries = [
            Entry("Length", NUMBER, lambda: channel.length,
                  lambda ticks: put(set_length(channel, ticks), "Change the length"), (),
                  SHORTEST, LONGEST, _TICKS, f"Notes after it are cut off. {_TIP}", step=48),
            Entry("Repeats for ever", CHECK, lambda: int(channel.again is not None),
                  lambda on: put(set_again(channel, 0 if on else None), "Change the repeat")),
        ]  # fmt: skip
        if channel.again is not None:
            entries.append(
                Entry("Repeats from", NUMBER, lambda: channel.again,
                      lambda ticks: put(move_again(channel, ticks), "Change the repeat"), (),
                      0, latest_again(channel), _TICKS, _TIP, step=48)
            )  # fmt: skip
        return entries

    # Commands

    def _entries(self, place: int) -> list[Entry]:
        change = self._channel.changes[place]
        if change.code == AGAIN:
            return []

        def put(new: Change, name: str) -> None:
            self._put(place, new, (place, change.code, name, self._turn))

        when = Entry("At", NUMBER, lambda: change.at,
                     lambda ticks: self.move(place, ticks), (), 0, self._channel.length, _TICKS,
                     _TIP, step=12)  # fmt: skip
        return [*self._words.entries(change, put), when]

    def _put(self, place: int, new: Change, merge: object = None) -> None:
        channel, self._next = put_change(self._channel, place, new)
        self.edited.emit(channel, "Change a command", merge)

    def move(self, place: int, at: int) -> None:
        change = self._channel.changes[place]
        self._put(place, replace(change, at=at), ("move", change.code, self._turn))

    def add_kind(self, kind: Kind) -> None:
        values = kind.new
        at = real_time(self._channel, self._cursor)
        at = self._channel.length if at is None else at
        if kind.code == INSTRUMENT:
            # The one that plays there already, or the first one.
            found = [c for c in self._channel.changes if c.code == INSTRUMENT and c.at <= at]
            values = found[-1].values if found else kind.new if self._song else bytes(1)
        new = Change(at, kind.code, values)
        channel, self._next = add_change(self._channel, new)
        self.edited.emit(channel, "Add a command", None)

    def _remove(self) -> None:
        self._next = self.at
        self.edited.emit(remove_change(self._channel, self.at), "Remove a command", None)
