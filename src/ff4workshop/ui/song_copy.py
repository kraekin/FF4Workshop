"""Chooses the song that becomes a copy of another one."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget

from ff4workshop.model.data_refs import SONG, DataRef
from ff4workshop.services.sound.book import SONGS, SoundBook
from ff4workshop.ui.entry_fields import new_form
from ff4workshop.ui.fields import SearchCombo
from ff4workshop.ui.kit import XL, L, mark, set_margins

_WIDTH = 440


class SongCopyDialog(QDialog):
    def __init__(self, parent: QWidget, book: SoundBook, song: int) -> None:
        super().__init__(parent)
        self.setWindowTitle("Copy a song")
        self._book = book
        self.target = SearchCombo()
        rows = [(r.ref.index, r.name) for r in book.rows() if r.group == SONGS]
        # The ones that nothing uses come first.
        rows = sorted((r for r in rows if r[0] != song), key=lambda r: not book.is_free(r[0]))
        self.target.set_names([name for _, name in rows], [number for number, _ in rows])
        self.note = mark(QLabel(wordWrap=True), role="hint")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.accept_button = buttons.addButton(
            "Copy song", QDialogButtonBox.ButtonRole.AcceptRole
        )  # fmt: skip
        self.accept_button.setDefault(True)
        form = new_form()
        form.addRow("Song", QLabel(book.name(DataRef(SONG, song))))
        form.addRow("Copy to", self.target)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addLayout(form)
        layout.addWidget(self.note)
        layout.addStretch(1)
        layout.addWidget(buttons)
        self.setMinimumWidth(_WIDTH)
        self.target.activated.connect(lambda _: self._show())
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._show()

    def _show(self) -> None:
        song = self.target.currentData()
        uses = sum(map(len, self._book.uses(DataRef(SONG, song)).values()))
        where = "1 place" if uses == 1 else f"{uses} places"
        self.note.setText(
            "Nothing plays this song yet, so it is free for a new one." if self._book.is_free(song)
            else "This replaces a song that nothing plays." if not uses
            else f"This replaces a song that {where} in the game play."
            if uses != 1 else f"This replaces a song that {where} in the game plays."
        )  # fmt: skip
