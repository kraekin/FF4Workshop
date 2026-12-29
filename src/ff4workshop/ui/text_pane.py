"""The right side of the text window: one text, how it looks, and where it is used."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import DataError
from ff4workshop.model.texts import TextRef
from ff4workshop.services.text_codes import page_break
from ff4workshop.services.text_picture import TextPicture
from ff4workshop.services.text_uses import TextUses
from ff4workshop.services.texts import KINDS, TextKind, Texts, kind_of
from ff4workshop.services.use import Use
from ff4workshop.ui.kit import L, M, mark, set_margins
from ff4workshop.ui.text_editor import InsertMenu, TextField
from ff4workshop.ui.text_preview import TextPreview

_USE = Qt.ItemDataRole.UserRole
_NOWHERE = "Nothing in the game's data uses this text."
_IN_BATTLE = "The game shows battle messages by itself, so it is not known where they are used."
_ROW_HEIGHT, _FIELD_HEIGHT = 46, 110
_NO_LIMIT = 16777215
_SCROLL_ROWS = 10
"""How many rows of the prophecy or the credits the preview shows around the cursor."""


_NAMES = {
    table for kind in KINDS if kind.one_row
    and kind.key not in ("title", "battle", "message", "description", "menu")
    for table in kind.tables
}  # fmt: skip


class TextPane(QWidget):
    edited = Signal()
    follow = Signal(int, int, int)
    undo_wanted = Signal()
    redo_wanted = Signal()

    def __init__(self, texts: Texts, uses: TextUses) -> None:
        super().__init__()
        self._texts, self._uses = texts, uses
        self.ref: TextRef | None = None
        self.drafts: dict[TextRef, str] = {}
        """Texts with a mistake. They stay here until they are right."""
        self._menus: dict[str, InsertMenu] = {}
        self._songs: list[str] = []
        self.name = mark(QLabel("Nothing selected"), role="heading")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.note = mark(QLabel(wordWrap=True), role="hint")
        self.icon = QComboBox(toolTip="The icon in front of the name")
        self.insert = QPushButton("Insert")
        self.wrap = QPushButton("Fix long rows")
        self.restore = QPushButton("Restore original")
        self.field = TextField(self._is_code)
        self.message = mark(QLabel(wordWrap=True), role="hint")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.preview = TextPreview(TextPicture(texts.session), texts.maps.labels)
        self.used = QListWidget()
        self.used.setToolTip("Double-click to show it on the map")
        self._build()
        self.field.textChanged.connect(self._typed)
        self.field.cursorPositionChanged.connect(self._follow_cursor)
        self.field.undo_wanted.connect(self.undo_wanted)
        self.field.redo_wanted.connect(self.redo_wanted)
        self.icon.activated.connect(self._change_icon)
        self.wrap.clicked.connect(self._fix_rows)
        self.restore.clicked.connect(self._restore)
        self.used.itemDoubleClicked.connect(self._show_use)
        self.load(None)

    def _is_code(self, code: str) -> bool:
        return self.ref is not None and self._texts.is_code(self.ref, code)

    def _build(self) -> None:
        tools = set_margins(QHBoxLayout(), 0, M)
        tools.addWidget(self.icon)
        tools.addWidget(self.insert)
        tools.addWidget(self.wrap)
        tools.addStretch(1)
        tools.addWidget(self.restore)
        head = set_margins(QVBoxLayout(), 0, 0)
        head.addWidget(self.name)
        head.addWidget(self.note)
        # Room for a row, so that the preview does not jump while typing.
        self.message.setMinimumHeight(self.message.fontMetrics().height())
        self.message.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.used.setMinimumHeight(64)
        layout = set_margins(QVBoxLayout(self), 0, M)
        layout.addLayout(head)
        layout.addLayout(tools)
        layout.addWidget(self.field, 3)
        layout.addWidget(self.message)
        layout.addWidget(self.preview)
        layout.addSpacing(L - M)
        layout.addWidget(QLabel("Used by"))
        layout.addWidget(self.used, 1)

    # Showing

    def load(self, ref: TextRef | None) -> None:
        """Show a text, or how it is now after a change elsewhere."""
        other = ref != self.ref
        self.ref = ref
        self.setEnabled(ref is not None)
        if ref is None:
            self.name.setText("Nothing selected")
            self._show_field("")
            self.message.clear()
            self.used.clear()
            return
        kind = kind_of(ref)
        self.name.setText(self._texts.title(ref))
        self.note.setText(kind.note)
        self.note.setVisible(bool(kind.note))
        self._load_icon(ref)
        self._show_field(self.drafts.get(ref, self._texts.get(ref)))
        if other:
            if not kind.scrolls:
                self.insert.setMenu(self._menu(kind))
            cursor = self.field.textCursor()
            cursor.setPosition(0)
            self.field.setTextCursor(cursor)
            self.preview.page = 0
        one_row = kind.one_row
        self.wrap.setVisible(kind.pages)
        self.insert.setVisible(not kind.scrolls)
        self.field.setMinimumHeight(_ROW_HEIGHT if one_row else _FIELD_HEIGHT)
        self.field.setMaximumHeight(_ROW_HEIGHT if one_row else _NO_LIMIT)
        self._load_uses(ref, kind)
        self._check()

    def _show_field(self, text: str) -> None:
        with QSignalBlocker(self.field):
            self.field.show_text(text)

    def _menu(self, kind: TextKind) -> InsertMenu:
        labels = self._texts.maps.labels
        songs = [labels.song(i) for i in range(labels.song_count)]
        if songs != self._songs:
            # Songs have other names now.
            self._menus, self._songs = {}, songs
        if kind.key not in self._menus:
            menu = InsertMenu(kind, self._texts.codes, labels)
            menu.chosen.connect(self.field.insert)
            menu.page_wanted.connect(self._new_page)
            self._menus[kind.key] = menu
        return self._menus[kind.key]

    def _load_icon(self, ref: TextRef) -> None:
        has_icon = self._texts.has_icon(ref)
        self.icon.setVisible(has_icon)
        if has_icon:
            with QSignalBlocker(self.icon):
                self.icon.clear()
                for tile, name in self._texts.icon_choices(ref.table).items():
                    self.icon.addItem(name, tile)
                self.icon.setCurrentIndex(self.icon.findData(self._texts.icon(ref)))

    def _load_uses(self, ref: TextRef, kind: TextKind) -> None:
        self.used.clear()
        for use in self._uses.of(ref):
            item = QListWidgetItem(use.text, self.used)
            item.setData(_USE, use)
        if not self.used.count():
            text = _NOWHERE
            if kind.key == "message":
                text = _IN_BATTLE
            elif kind.key == "menu":
                text = "Shown in the menu that its name says."
            elif ref.table in _NAMES:
                text = f"Shown wherever the game names this {kind.one.lower()}."
            item = QListWidgetItem(text, self.used)
            item.setFlags(Qt.ItemFlag.NoItemFlags)

    def uses_of(self, ref: TextRef) -> list[Use]:
        return self._uses.of(ref)

    def _show_use(self, item: QListWidgetItem) -> None:
        use: Use | None = item.data(_USE)
        if use and use.place:
            self.follow.emit(*use.place)

    # Changing

    def _typed(self) -> None:
        if self.ref is None:
            return
        text = self.field.toPlainText()
        try:
            self._texts.set(self.ref, text, typing=True)
        except DataError:
            self.drafts[self.ref] = text
            self._check()
            return
        self.drafts.pop(self.ref, None)
        self._check()
        self.edited.emit()

    def _check(self) -> None:
        """Say what is wrong with the text, and show what is right in the preview."""
        text, kind = self.field.toPlainText(), kind_of(self.ref)
        self.restore.setEnabled(self._may_restore())
        problem = ""
        long_rows = False
        try:
            self._texts.encode(self.ref, text)
        except DataError as error:
            problem = f"Not saved in the project yet. {error}."
        if kind.pages:
            long_rows = self._show_pages(text if not problem else None)
        elif kind.scrolls:
            self._show_scroll()
        else:
            tiles = self._texts.row_tiles(self.ref)
            width = self._texts.width(self.ref) + self._texts.has_icon(self.ref)
            self.preview.show_row(tiles, width, self._room_in_row(text))
        fixed = kind.pages and self._wrapped() != text
        self.wrap.setEnabled(fixed)
        self.wrap.setToolTip(
            "Break the rows that are too long between words" if fixed else "Every row fits"
        )
        if long_rows and not problem:
            mark(self.message, role="hint").setText("A row is too long, so a word is split.")
        else:
            mark(self.message, role="error" if problem else "hint").setText(problem)

    def _room_in_row(self, text: str) -> str:
        return f"{self._texts.codes.width(text)} of {self._texts.width(self.ref)} letters"

    def _show_scroll(self) -> None:
        """Show the rows around the cursor, as they are in the project."""
        rows = self._texts.scroll_tiles(self.ref)
        row = self.field.before_cursor.count("\n")
        first = max(0, min(row - _SCROLL_ROWS // 2, len(rows) - _SCROLL_ROWS))
        note = f"Row {row + 1} of {len(rows)}"
        self.preview.show_rows(rows[first:][:_SCROLL_ROWS], self._texts.width(self.ref), note)

    def _show_pages(self, text: str | None) -> bool:
        """Show the page with the cursor. True if a word is split at the end of a row."""
        layout = self._texts.layout(self.ref, text)
        self.preview.show_dialogue(layout, self._page_at_cursor() if text is not None else None)
        return any(page.split for page in layout.pages)

    def _page_at_cursor(self) -> int | None:
        before = self.field.before_cursor
        if not before:
            return 0
        try:
            return len(self._texts.layout(self.ref, before).pages) - 1
        except DataError:
            return None

    def _follow_cursor(self) -> None:
        if self.ref and kind_of(self.ref).scrolls:
            self._show_scroll()
        elif self.ref and kind_of(self.ref).pages and self.ref not in self.drafts:
            page = self._page_at_cursor()
            if page is not None:
                self.preview.show_page(page)

    def _new_page(self) -> None:
        try:
            used = self._texts.layout(self.ref, self.field.before_cursor).rows_used
        except DataError:
            used = 1
        self.field.insert(page_break(used))

    def _fix_rows(self) -> None:
        self._texts.session.end_merge()
        self.field.replace_text(self._wrapped())

    def _wrapped(self) -> str:
        """The text without long rows. Rows of the original game stay as they are."""
        original = (self._texts.original(self.ref) or "").split("\n")
        return self._texts.codes.wrap(self.field.toPlainText(), keep=original)

    def _may_restore(self) -> bool:
        original = self._texts.original(self.ref)
        changed = self.ref in self.drafts or self._texts.is_changed(self.ref)
        self.restore.setToolTip(
            "This line is not in the original game" if original is None
            else "Put the text of the original game back" if changed
            else "This text is not changed"
        )  # fmt: skip
        return original is not None and changed

    def _restore(self) -> None:
        self.drafts.pop(self.ref, None)
        self._texts.restore(self.ref)
        self.load(self.ref)
        self.edited.emit()

    def _change_icon(self) -> None:
        self._texts.set_icon(self.ref, self.icon.currentData())
        self._check()
        self.edited.emit()
