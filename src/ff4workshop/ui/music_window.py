"""The window for music and sound: songs, sound effects, instruments, and where music plays."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.codecs import brr
from ff4workshop.codecs.song import INSTRUMENT as USES
from ff4workshop.codecs.song import QUARTER, Channel
from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import INSTRUMENT, MUSIC_PLACES, SONG, SOUND, DataRef
from ff4workshop.rom.space import SAMPLE_COUNT
from ff4workshop.services.sound.book import SoundBook, SoundPage
from ff4workshop.services.sound.changes import BPM, EFFECT_TEMPO, clock_text
from ff4workshop.services.sound.memory import OWN_SAMPLE
from ff4workshop.ui.channel_panel import ChannelPanel
from ff4workshop.ui.data_form import DataForm
from ff4workshop.ui.kit import XL, L, M, WindowState, set_margins
from ff4workshop.ui.listening import listener
from ff4workshop.ui.music_files import MusicFiles
from ff4workshop.ui.piano_roll import DRAW, SELECT
from ff4workshop.ui.picture_list import PictureList
from ff4workshop.ui.player_bar import PlayerBar
from ff4workshop.ui.roll_editor import RollEditor
from ff4workshop.ui.room import make_room
from ff4workshop.ui.use_tree import UseTree
from ff4workshop.ui.wave_view import WaveView

_LABELS = 100


class MusicWindow(QDialog):
    edited = Signal()
    show_data = Signal(object)

    def __init__(self, book: SoundBook, parent: QWidget, shortcuts: list[QAction]) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setWindowTitle("Music and sound")
        self.addActions(shortcuts)
        self.book = book
        self._state = WindowState("music")
        self._shown: DataRef | None = None
        self.page: SoundPage | None = None
        self._sizes: list[int] = []
        self._wide = False
        self.list = PictureList(book)
        self.uses = UseTree()
        self.player = PlayerBar()
        self.editor = RollEditor()
        self.roll = self.editor.roll
        self.wave = WaveView()
        self.form = DataForm(_LABELS)
        self.panel = ChannelPanel(self.editor.only, self.editor.unused)
        self.midi = QPushButton("Import MIDI...", autoDefault=False)
        self.midi.setToolTip("Replace this song with one from a MIDI file")
        self.clear = QPushButton("Start empty", autoDefault=False)
        self.clear.setToolTip("Remove all notes, to write something new")
        self.replace = QPushButton("Replace from WAV...", autoDefault=False)
        self.replace.setToolTip("Put a recording in place of this instrument")
        self.new = QPushButton("Add from WAV...", autoDefault=False)
        self.restore = QPushButton("Restore original", autoDefault=False)
        self.files = MusicFiles(self)
        self._build()
        self._connect()
        self._state.restore(self, self._splitters)
        self.list.fill()
        # The keys for playing would write in the search box.
        self.list.list.setFocus()

    # Building

    def _build(self) -> None:
        left, middle, right = QWidget(), QWidget(), QWidget()
        self.parts = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.parts.addWidget(self.list)
        self.parts.addWidget(self.uses)
        self.parts.setStretchFactor(0, 1)
        self.parts.setSizes([560, 200])
        column = set_margins(QVBoxLayout(left), 0, M)
        column.addWidget(self.parts, 1)
        row = set_margins(QHBoxLayout(), 0, M)
        row.addWidget(self.uses.go)
        row.addStretch(1)
        column.addLayout(row)
        column = set_margins(QVBoxLayout(middle), 0, L)
        column.setContentsMargins(M, 0, M, 0)
        column.addWidget(self.player)
        column.addWidget(self.editor, 1)
        column.addWidget(self.wave, 1)
        self.side = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.side.addWidget(self.form)
        self.side.addWidget(self.panel)
        self.side.setSizes([330, 430])
        column = set_margins(QVBoxLayout(right), 0, M)
        column.addWidget(self.side, 1)
        row = set_margins(QHBoxLayout(), 0, M)
        for button in (self.midi, self.clear, self.replace, self.new):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.restore)
        self.split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        for widget in (left, middle, right):
            self.split.addWidget(widget)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([240, 780, 340])
        left.setMinimumWidth(190)
        left.setMaximumWidth(420)
        middle.setMinimumWidth(640)
        right.setMinimumWidth(345)
        self._middle = middle
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split, 1)
        layout.addLayout(row)
        self._splitters = [self.split, self.parts, self.side]
        self.setMinimumSize(1230, 700)
        self.resize(1440, 900)

    def _connect(self) -> None:
        self.list.chosen.connect(self._chosen)
        self.uses.show_data.connect(self._go_to)
        self.form.wanted.connect(self.do)
        self.player.play_wanted.connect(self.toggle)
        self.player.save_wanted.connect(self.files.save)
        self.player.start.clicked.connect(lambda: self._from_start())
        self.roll.edited.connect(lambda channel, name: self._put(channel, name))
        self.roll.heard.connect(self._hear)
        self.roll.cursor_moved.connect(self._show_time)
        self.roll.cursor_moved.connect(self.panel.set_cursor)
        self.roll.change_chosen.connect(self.panel.choose)
        self.roll.change_moved.connect(self.panel.move)
        self.panel.chosen.connect(self.roll.choose_change)
        self.panel.edited.connect(self._put)
        self.editor.channel_chosen.connect(lambda _: self._show_channel(new=True))
        self.editor.channel_added.connect(self._add_channel)
        self.editor.channel_removed.connect(self._remove_channel)
        self.editor.silent_changed.connect(listener().player.set_silent)
        self.editor.beats_changed.connect(lambda _: self._show_channel())
        self.midi.clicked.connect(self.files.import_song)
        self.replace.clicked.connect(lambda: self.files.import_instrument(add=False))
        self.new.clicked.connect(lambda: self.files.import_instrument(add=True))
        self.clear.clicked.connect(lambda: self.do(self.page.tune.clear, new=True))
        self.restore.clicked.connect(lambda: self.do(lambda: self.book.restore(self.ref), new=True))
        listener().changed.connect(self._show_playing)
        listener().ticked.connect(self._ticked)
        for key, work in (
            ("Space", self.toggle), ("Home", self._from_start),
            ("V", lambda: self.editor.set_tool(SELECT)), ("B", lambda: self.editor.set_tool(DRAW)),
        ):  # fmt: skip
            action = QAction(self)
            action.setShortcut(key)
            action.triggered.connect(work)
            self.addAction(action)

    # Showing

    @property
    def ref(self) -> DataRef | None:
        return self._shown

    def show_one(self, ref: DataRef) -> None:
        self.list.show_one(ref)

    def refresh(self) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        self.list.fill(self._shown)

    def _go_to(self, ref: DataRef) -> None:
        if ref.kind in (SONG, SOUND, INSTRUMENT, MUSIC_PLACES):
            self.show_one(ref)
        else:
            self.show_data.emit(ref)

    def _chosen(self) -> None:
        ref, new = self.list.ref, self.list.ref != self._shown
        self._shown = ref
        if new:
            listener().stop(self)
        for widget in (self.side, self.restore):
            widget.setVisible(ref is not None)
        self.page = page = self.book.page(ref) if ref else None
        self.uses.show_uses(self.book.uses(ref) if ref else {})
        kind = ref.kind if ref else None
        rules = kind == MUSIC_PLACES
        self.uses.setVisible(not rules)
        self.uses.go.setVisible(not rules)
        self.midi.setVisible(kind == SONG)
        self.clear.setVisible(kind in (SONG, SOUND))
        self.replace.setVisible(kind == INSTRUMENT)
        self.new.setVisible(kind == INSTRUMENT)
        if page is None:
            self._show_middle(False)
            return
        self._show_middle(not rules)
        self.form.show_sections(ref, list(page.sections), self.book.technical(ref))
        self.editor.setVisible(page.tune is not None)
        self.panel.setVisible(page.tune is not None)
        self.player.start.setVisible(page.tune is not None)
        self.wave.setVisible(kind == INSTRUMENT)
        added = kind == INSTRUMENT and ref.index > SAMPLE_COUNT
        self.restore.setText("Remove" if added else "Restore original")
        self.restore.setEnabled(added or self.book.is_changed(ref))
        if page.tune:
            self._show_tune(new=new)
        elif kind == INSTRUMENT:
            self._show_instrument()
        self._show_time()

    def _show_middle(self, on: bool) -> None:
        """Without the middle, the form gets its room and not the list."""
        if on == self._middle.isVisibleTo(self.split) and on != self._wide:
            return
        if not on:
            self._sizes = self.split.sizes()
        self._wide = not on
        self._middle.setVisible(on)
        if on and self._sizes:
            self.split.setSizes(self._sizes)
        elif not on:
            self.split.setSizes([self._sizes[0], 0, sum(self._sizes[1:])])

    def _show_tune(self, *, new: bool = False) -> None:
        tune = self.page.tune
        names = [self.book.main_instrument(tune, i) for i in range(tune.count)]
        self.editor.show_tune(tune.channels, names, tune.size, song=tune.is_song, new=new)
        self._show_channel(new=new)

    def _show_channel(self, *, new: bool = False) -> None:
        tune, number = self.page.tune, self.editor.active
        title = f"Channel {number + 1}: {self.book.main_instrument(tune, number)}"
        words, beats = self.book.words(tune), self.roll.state.beats
        channel = tune.channels[number]
        self.panel.load(title, channel, words, song=tune.is_song, beats=beats, new=new)

    def _show_instrument(self) -> None:
        sample = self.book.instruments.sample(self.ref.index)
        values = brr.decode(sample.data)
        loop = None
        if brr.repeats(sample.data):
            loop = sample.loop // brr.BLOCK * brr.VALUES, len(values)
        self.wave.show_wave(values, loop)
        can_add = self.book.session.expanded
        self.new.setEnabled(can_add)
        self.new.setToolTip(
            "Add a recording as a new instrument" if can_add
            else "New instruments need the expanded ROM. See File > ROM size and free space"
        )  # fmt: skip

    # Playing

    def toggle(self) -> None:
        listener().toggle(self._piece, self)

    def _piece(self):
        if self.page is None or self.ref.kind == MUSIC_PLACES:
            return None
        if self.page.tune is None:
            return self.book.piece(self.ref)
        cursor, silent = self.roll.state.cursor, self.editor.silent
        start = cursor if cursor < self.page.tune.length else 0
        try:
            return self.page.tune.piece(start, silent)
        except WorkshopError as error:
            self.warn(error)
            return None

    def _from_start(self) -> None:
        self.roll.horizontalScrollBar().setValue(0)
        self.roll.set_cursor(0)
        if listener().is_playing(self):
            listener().stop()
            self.toggle()

    def _hear(self, pitch: int) -> None:
        """Let a note be heard with the instrument of the channel, unless the song plays."""
        if self.page.tune is None or listener().is_playing(self):
            return
        tune, channel = self.page.tune, self.roll.state.channel
        code = None
        for change in channel.changes if channel else ():
            if change.code == USES and (code is None or change.at <= self.roll.state.cursor):
                code = change.values[0]
        slots = self.book.instruments.slots(tune.ref.index) if tune.is_song else []
        if code is not None and 0 <= code - OWN_SAMPLE < len(slots):
            number = slots[code - OWN_SAMPLE]
            listener().play(self.book.instruments.piece(number, pitch), "note")

    def _show_playing(self) -> None:
        on = listener().is_playing(self)
        self.player.show_playing(on)
        if not on:
            self.roll.set_playhead(None)
            self._show_time()

    def _ticked(self, tick: int) -> None:
        if not listener().is_playing(self) or self.page is None or self.page.tune is None:
            return
        length = self.page.tune.length
        shown = tick
        if tick > length and self.page.tune.is_endless:
            # The longest channel says where the song is.
            longest = max((c for c in self.page.tune.channels if c), key=lambda c: c.length)
            if longest.again is not None:
                part = longest.length - longest.again
                shown = longest.again + (tick - longest.again) % part
        self.roll.set_playhead(shown)
        self._show_time()

    def _show_time(self, *_) -> None:
        if self.page is None or self.page.tune is None:
            self.player.time.setText("")
            return
        state = self.roll.state
        at = state.playhead if state.playhead is not None else state.cursor
        text = f"Measure {clock_text(at, state.beats)}"
        if not self.page.tune.is_song:
            text += f",  {at / (EFFECT_TEMPO * BPM * QUARTER / 60):.2f} s"
        self.player.time.setText(text)

    # Changing

    def _put(self, channel: Channel, name: str, merge: object = None) -> None:
        number, tune = self.editor.active, self.page.tune
        self.do(lambda: tune.write_channel(number, channel, name, merge and (number, merge)))

    def _add_channel(self, number: int) -> None:
        tune = self.page.tune
        self.do(lambda: tune.write_channel(number, tune.new_channel(), "Add a channel"))

    def _remove_channel(self, number: int) -> None:
        self.do(lambda: self.page.tune.write_channel(number, None, "Remove a channel"))

    def do(self, work: Callable[[], object], *, new: bool = False) -> None:
        try:
            work()
        except (WorkshopError, OSError) as error:
            self.warn(error)
        else:
            make_room(self, self.book.session)
        if new:
            self._shown = None
            self.list.fill(self.list.ref)
        else:
            self.refresh()
        self.edited.emit()

    def warn(self, error: Exception) -> None:
        box = QMessageBox(
            QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.", parent=self
        )
        box.setInformativeText(f"{error}.")
        box.exec()

    def hideEvent(self, event) -> None:  # noqa: N802
        listener().stop(self)
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._show_middle(True)
        self._state.save(self, self._splitters)
        event.accept()

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()
