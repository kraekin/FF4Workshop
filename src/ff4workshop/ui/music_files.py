"""Files for the music window: saving WAV files, and importing WAV and MIDI files."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QDialog

from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import INSTRUMENT, DataRef
from ff4workshop.services.sound.arrange import Result
from ff4workshop.services.sound.instruments import Sample
from ff4workshop.services.sound.midi import read_midi
from ff4workshop.services.sound.recording import save_sample
from ff4workshop.services.sound.wav import read_recording
from ff4workshop.ui.instrument_dialog import InstrumentDialog
from ff4workshop.ui.listening import listener
from ff4workshop.ui.midi_dialog import MidiDialog

if TYPE_CHECKING:
    from ff4workshop.ui.music_window import MusicWindow


class MusicFiles:
    def __init__(self, window: MusicWindow) -> None:
        self._window = window

    def save(self) -> None:
        """Save what the window shows as a sound file."""
        window, bar = self._window, self._window.player
        name = window.page.name
        if window.ref.kind == INSTRUMENT:
            sample = window.book.instruments.sample(window.ref.index)
            bar.save_as(name, lambda path: save_sample(path, sample))
            return
        tune = window.page.tune
        # A song that never ends is saved until its repeated part has been heard twice.
        ticks = tune.twice if tune.is_endless and tune.is_song else None
        piece = tune.piece(0, window.editor.silent)
        bar.save_as(name, lambda path: bar.write(path, piece, ticks))

    def _open(self, title: str, kinds: str, read):
        """The chosen file and what is in it, or None."""
        path = self._window.player.choose(title, kinds)
        if path is None:
            return None
        try:
            found = read(path)
        except (WorkshopError, OSError) as error:
            self._window.warn(error)
            return None
        listener().stop()
        return path, found

    # Songs

    def import_song(self) -> None:
        kinds = "MIDI files (*.mid *.midi *.rmi)"
        opened = self._open("Choose a MIDI file", kinds, lambda path: read_midi(path.read_bytes()))
        if opened is None:
            return
        path, midi = opened
        dialog = MidiDialog(self._window, self._window.book.instruments, midi, path.stem)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.put_song(dialog.result_song, dialog.name.text())

    def put_song(self, result: Result, name: str) -> None:
        """Put it in place of the song that is shown."""
        book, tune, ref = self._window.book, self._window.page.tune, self._window.ref

        def work() -> None:
            with book.session.step("Import a MIDI file", ref):
                result.put(book.instruments, tune)
                if name.strip():
                    book.rename(ref, name)

        self._window.do(work, new=True)

    # Instruments

    def import_instrument(self, *, add: bool) -> None:
        opened = self._open("Choose a recording", "WAV files (*.wav)", read_recording)
        if opened is None:
            return
        path, recording = opened
        session = self._window.book.session
        dialog = InstrumentDialog(self._window, session, recording, path.stem, add=add)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.put_instrument(dialog.sample, dialog.name.text() if add else None)

    def put_instrument(self, sample: Sample, name: str | None = None) -> None:
        """Add it if it has a name, or put it in place of the one that is shown."""
        window = self._window
        instruments, number = window.book.instruments, window.ref.index
        if name is None:
            window.do(lambda: instruments.put(number, sample))
            return
        made: list[int] = []
        window.do(lambda: made.append(instruments.add(sample, name.strip() or "New instrument")))
        if made:
            window.show_one(DataRef(INSTRUMENT, made[0]))
