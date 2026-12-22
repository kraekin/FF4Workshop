"""Typing a text: the field, colours for its codes, and the menu to insert them."""

import re
from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QKeySequence,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QMenu, QPlainTextEdit

from ff4workshop.services.labels import Labels
from ff4workshop.services.text_codes import TOKEN, TextCodes, pause
from ff4workshop.services.texts import TextKind
from ff4workshop.ui.kit import ACCENT, COLORS

_PAUSES = (0.5, 1, 1.5, 2, 3, 4, 6, 8, 12)
_BATTLE_PARTS = (
    ("A number", "{amount}"),
    ("A second number", "{amount2}"),
    ("Who it is about", "{who}"),
    ("The item found", "{found}"),
    ("The spell learned", "{learned}"),
    ("The condition", "{status}"),
)
_ICON_NAMES = {
    "darksword": "Dark sword", "paladin": "Paladin sword", "music": "Harp",
    "black": "Black magic", "white": "White magic", "call": "Call magic",
}  # fmt: skip


class _Colours(QSyntaxHighlighter):
    """Codes stand out from what people say. Wrong ones are red."""

    def __init__(self, document: QTextDocument, is_code: Callable[[str], bool]) -> None:
        super().__init__(document)
        self._is_code = is_code
        self._code, self._wrong = QTextCharFormat(), QTextCharFormat()
        self._code.setForeground(QColor(ACCENT))
        self._wrong.setForeground(QColor(COLORS["danger"]))

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        for match in re.finditer(r"[{}]", text):
            self.setFormat(match.start(), 1, self._wrong)
        for match in TOKEN.finditer(text):
            right = self._is_code(match.group())
            self.setFormat(match.start(), len(match.group()), self._code if right else self._wrong)


class TextField(QPlainTextEdit):
    undo_wanted = Signal()
    redo_wanted = Signal()

    def __init__(self, is_code: Callable[[str], bool]) -> None:
        super().__init__()
        self.setObjectName("game_text")
        # Undo belongs to the project, so that it is the same in every window.
        self.setUndoRedoEnabled(False)
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setStyleSheet(
            "QPlainTextEdit#game_text { font-family: Consolas, monospace; font-size: 11pt; }"
        )
        self._colours = _Colours(self.document(), is_code)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo_wanted.emit()
        elif event.matches(QKeySequence.StandardKey.Redo):
            self.redo_wanted.emit()
        else:
            super().keyPressEvent(event)

    @property
    def before_cursor(self) -> str:
        """The text up to the cursor, without a code that it is in the middle of."""
        text, place = self.toPlainText(), self.textCursor().position()
        for match in TOKEN.finditer(text):
            if match.start() < place < match.end():
                place = match.start()
        return text[:place]

    def show_text(self, text: str) -> None:
        """Replace the text, and keep the cursor about where it was."""
        if text == self.toPlainText():
            return
        place = self.textCursor().position()
        self.setPlainText(text)
        cursor = self.textCursor()
        cursor.setPosition(min(place, len(text)))
        self.setTextCursor(cursor)

    def insert(self, code: str) -> None:
        self.insertPlainText(code)
        self.setFocus()

    def replace_text(self, text: str) -> None:
        """Change the text as if it was typed."""
        cursor = self.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)


class InsertMenu(QMenu):
    chosen = Signal(str)
    page_wanted = Signal()

    def __init__(self, kind: TextKind, codes: TextCodes, labels: Labels) -> None:
        super().__init__()
        self.setToolTipsVisible(True)
        in_battle = kind.key in ("battle", "message")
        dialogue = kind.width is None
        if dialogue or in_battle:
            names = self._list("&Name")
            names.setToolTipsVisible(True)
            for name in codes.names:
                self._code(names, name, f"{{{name}}}", "The game shows the name the player chose")
        if in_battle:
            for text, code in _BATTLE_PARTS:
                self._code(self, text, code)
        icons = self._list("&Icon")
        for name in codes.icons:
            self._code(icons, _ICON_NAMES.get(name, name.capitalize()), f"{{{name}}}")
        if dialogue:
            self._add_dialogue(labels)

    def _add_dialogue(self, labels: Labels) -> None:
        self._code(self, "I&tem", "{item}", "The item the party just found or chose")
        self._code(self, "&Amount of GP", "{gp}", "The amount the event is about")
        self.addSeparator()
        new_page = self.addAction("New &page")
        new_page.triggered.connect(self.page_wanted)
        self._code(self, "&Blank row", "\n{line}")
        self.addSeparator()
        pauses = self._list("P&ause")
        pauses.setToolTipsVisible(True)
        for length in _PAUSES:
            name = "1 second" if length == 1 else f"{length:g} seconds"
            self._code(pauses, name, pause(length), "The page goes on by itself after this")
        songs = self._list("&Song")
        for number in range(1, labels.song_count):
            self._code(songs, labels.song(number), f"{{song:{number}}}")
        self._code(self, "&Close the window here", "{close}", "The window closes without a button")

    def _list(self, name: str) -> QMenu:
        menu = self.addMenu(name)
        menu.setStyleSheet("QMenu { menu-scrollable: 1; }")
        return menu

    def _code(self, menu: QMenu, name: str, code: str, tip: str = "") -> None:
        action = menu.addAction(name)
        action.setToolTip(tip)
        action.triggered.connect(lambda: self.chosen.emit(code))
