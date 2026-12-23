"""A text the way the game shows it, page by page."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from ff4workshop.services.labels import Labels
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.tune import song_piece
from ff4workshop.services.text_codes import seconds
from ff4workshop.services.text_layout import Layout
from ff4workshop.services.text_picture import TextPicture
from ff4workshop.ui.kit import M, S, mark, set_margins
from ff4workshop.ui.listening import ListenButton
from ff4workshop.ui.map_picture import colour_table, indexed_image

_DIALOGUE = QSize(240, 80)
_ZOOM = 2


class _Screen(QWidget):
    """The window of the game, twice as large."""

    def __init__(self) -> None:
        super().__init__()
        self._pixmap = QPixmap(_DIALOGUE)

    def show_picture(self, picture: QPixmap) -> None:
        self._pixmap = picture
        self.setFixedSize(picture.size() * _ZOOM)
        self.update()

    def paintEvent(self, _: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        size = self._pixmap.size() * _ZOOM
        painter.drawPixmap(0, 0, size.width(), size.height(), self._pixmap)
        painter.end()


class TextPreview(QWidget):
    def __init__(self, picture: TextPicture, labels: Labels) -> None:
        super().__init__()
        self._picture = picture
        self._labels = labels
        self._layout: Layout | None = None
        self.page = 0
        self.screen_ = _Screen()
        self.back = QToolButton(arrowType=Qt.ArrowType.LeftArrow, toolTip="Previous page")
        self.on = QToolButton(arrowType=Qt.ArrowType.RightArrow, toolTip="Next page")
        self.number = QLabel()
        self.note = mark(QLabel(wordWrap=True), role="hint")
        self.note.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.back.clicked.connect(lambda: self.show_page(self.page - 1))
        self.on.clicked.connect(lambda: self.show_page(self.page + 1))
        under = set_margins(QHBoxLayout(), 0, M)
        self.listen = ListenButton(self._music, "Listen to the song that starts here")
        for widget in (self.back, self.number, self.on, self.listen):
            under.addWidget(widget)
        under.addWidget(self.note, 1)
        layout = set_margins(QVBoxLayout(self), 0, S)
        layout.addWidget(self.screen_, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addLayout(under)

    def show_dialogue(self, layout: Layout, page: int | None = None) -> None:
        self._layout = layout
        self.show_page(self.page if page is None else page)

    def show_row(self, tiles: bytes, width: int, note: str) -> None:
        self._layout = None
        self._draw(*self._picture.row(tiles, width))
        self._show_buttons(1)
        self.note.setText(note)

    def show_rows(self, rows: list[bytes], width: int, note: str) -> None:
        """A part of a text that scrolls."""
        self._layout = None
        self._draw(*self._picture.rows(rows, width))
        self._show_buttons(1)
        self.note.setText(note)

    def show_page(self, page: int) -> None:
        if self._layout is None:
            return
        pages = self._layout.pages
        self.page = page = max(0, min(page, len(pages) - 1))
        self._draw(*self._picture.dialogue(pages[page]))
        self._show_buttons(len(pages))
        self.note.setText(self._describe(page))

    def _describe(self, number: int) -> str:
        page = self._layout.pages[number]
        last = number == len(self._layout.pages) - 1
        notes = [f"Starts the song {self._labels.song(song)}." for song in page.songs]
        after = "the window closes" if last else "the next page appears"
        if page.pause:
            notes.append(f"After {seconds(page.pause)}, {after} without a button.")
        elif page.closes:
            notes.append("The window closes at once.")
        else:
            notes.append(f"Waits for a button. Then {after}.")
        return " ".join(notes)

    def _music(self) -> Piece | None:
        songs = self._layout.pages[self.page].songs if self._layout else ()
        return song_piece(self._labels.session, songs[-1]) if songs else None

    def _show_buttons(self, pages: int) -> None:
        self.listen.setVisible(bool(self._layout and self._layout.pages[self.page].songs))
        for widget in (self.back, self.on, self.number):
            widget.setVisible(pages > 1)
        self.back.setEnabled(self.page > 0)
        self.on.setEnabled(self.page < pages - 1)
        self.number.setText(f"Page {self.page + 1} of {pages}")

    def _draw(self, pixels: bytes, width: int, height: int) -> None:
        # Colour 0 is where the map shows through.
        table = colour_table(self._picture.colours)
        self.screen_.show_picture(QPixmap.fromImage(indexed_image(pixels, width, height, table)))
        self.screen_.setAccessibleName("Preview")
