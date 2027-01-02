"""Playing in the music window: the song, single notes, and where the song is."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer

from ff4workshop.codecs.song import QUARTER
from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import MUSIC_PLACES
from ff4workshop.services.sound.changes import BPM, EFFECT_TEMPO, clock_text
from ff4workshop.services.sound.hearing import note_piece
from ff4workshop.ui.listening import listener

if TYPE_CHECKING:
    from ff4workshop.services.sound.player import Piece
    from ff4workshop.ui.music_window import MusicWindow

_SOON = 150
"""Milliseconds after an edit until it is heard, so that several in a row are one."""


class MusicPlaying(QObject):
    """The window is the owner of what plays, so that only its button shows it."""

    def __init__(self, window: MusicWindow) -> None:
        super().__init__(window)
        self._window = window
        self._soon = QTimer(self, singleShot=True, interval=_SOON)
        self._soon.timeout.connect(self._go_on)
        listener().changed.connect(self._show_playing)
        listener().ticked.connect(self._ticked)

    @property
    def _tune(self):
        page = self._window.page
        return page.tune if page else None

    def toggle(self) -> None:
        listener().toggle(self._piece, self._window)

    def _piece(self) -> Piece | None:
        window = self._window
        if window.page is None or window.ref.kind == MUSIC_PLACES:
            return None
        if self._tune is None:
            return window.book.piece(window.ref)
        cursor = window.roll.state.cursor
        return self._from(cursor if cursor < self._tune.length else 0)

    def _from(self, tick: int) -> Piece | None:
        try:
            return self._tune.piece(tick, self._window.editor.silent)
        except WorkshopError as error:
            self._window.warn(error)
            return None

    def from_start(self) -> None:
        roll = self._window.roll
        roll.horizontalScrollBar().setValue(0)
        roll.set_cursor(0)
        if listener().is_playing(self._window):
            listener().stop()
            self.toggle()

    def hear(self, pitch: int, tick: int) -> None:
        """Let a note be heard as the channel plays it at a time, unless the song plays."""
        channel = self._window.roll.channel_to_draw
        if self._tune is None or channel is None or listener().is_playing(self._window):
            return
        try:
            piece = note_piece(self._tune, channel, tick, pitch)
        except WorkshopError:
            return
        if piece:
            listener().play(piece, "note")

    # While it plays

    def edited(self) -> None:
        """Something has changed, which should be heard without starting again."""
        if listener().is_playing(self._window) and self._tune is not None:
            self._soon.start()

    def _go_on(self) -> None:
        if not listener().is_playing(self._window) or self._tune is None:
            return
        tick = self._window.roll.state.playhead or 0
        if tick >= self._tune.length:
            return
        try:
            piece = self._tune.piece(tick, self._window.editor.silent)
        except WorkshopError:
            return  # Playing it again says what is wrong.
        now = listener().player.piece
        if now and piece.memory != now.memory:
            listener().play(piece, self._window)

    def _show_playing(self) -> None:
        on = listener().is_playing(self._window)
        self._window.player.show_playing(on)
        if not on:
            self._window.roll.set_playhead(None)
            self.show_time()

    def _ticked(self, tick: int) -> None:
        tune = self._tune
        if not listener().is_playing(self._window) or tune is None:
            return
        shown = tick
        if tick > tune.length and tune.is_endless:
            # The longest channel says where the song is.
            longest = max((c for c in tune.channels if c), key=lambda c: c.length)
            if longest.again is not None:
                part = longest.length - longest.again
                shown = longest.again + (tick - longest.again) % part
        self._window.roll.set_playhead(shown)
        self.show_time()

    def show_time(self, *_) -> None:
        tune, time = self._tune, self._window.player.time
        if tune is None:
            time.setText("")
            return
        state = self._window.roll.state
        at = state.playhead if state.playhead is not None else state.cursor
        text = f"Measure {clock_text(at, state.beats)}"
        if not tune.is_song:
            text += f",  {at / (EFFECT_TEMPO * BPM * QUARTER / 60):.2f} s"
        time.setText(text)
