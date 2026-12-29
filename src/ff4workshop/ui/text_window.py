"""The window for all dialogue, names and messages."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import DataError
from ff4workshop.model.texts import TextRef
from ff4workshop.services.text_search import replace_all
from ff4workshop.services.text_uses import TextUses
from ff4workshop.services.texts import KINDS, MAP_LINES, Texts, kind_of
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.room import left_over, make_room
from ff4workshop.ui.text_list import SCOPES, TextList
from ff4workshop.ui.text_pane import TextPane

_SETTLED = 500
"""Milliseconds without typing before the other windows show a change."""
_SHOWN = 8
_FIRST_KIND = SCOPES.index(KINDS[0])


class TextWindow(QDialog):
    edited = Signal()
    """Texts have changed, and the user is not typing any more."""
    follow = Signal(int, int, int)
    test_wanted = Signal(object)
    undo_wanted = Signal()
    redo_wanted = Signal()

    def __init__(self, texts: Texts, uses: TextUses, parent: QWidget) -> None:
        super().__init__(parent)
        self._texts = texts
        self._state = WindowState("texts")
        self.setWindowTitle("Dialogue and text")
        self.setMinimumSize(1060, 660)
        self.resize(1240, 780)
        self.kinds = QListWidget()
        self.kinds.addItems([kind if isinstance(kind, str) else kind.name for kind in SCOPES])
        self.list = TextList(texts)
        self.pane = TextPane(texts, uses)
        self.add = QPushButton("Add a line")
        self.remove = QPushButton("Delete last line")
        self.room = QLabel()
        self.make_room = QPushButton("Expand the ROM...")
        self.test = mark(QPushButton("Show in the game"), primary=True)
        self._build()
        self._timer = QTimer(self, singleShot=True, interval=_SETTLED)
        self._timer.timeout.connect(self.edited)
        self._connect()
        self._state.restore(self, [self.split])
        self.kinds.setCurrentRow(_FIRST_KIND)

    def _build(self) -> None:
        self.kinds.setMinimumWidth(150)
        lines = set_margins(QHBoxLayout(), 0, M)
        lines.addWidget(self.add)
        lines.addWidget(self.remove)
        lines.addStretch(1)
        middle = QWidget()
        column = set_margins(QVBoxLayout(middle), 0, M)
        column.addWidget(self.list, 1)
        column.addLayout(lines)
        self.split = QSplitter(childrenCollapsible=False)
        for widget in (self.kinds, middle, self.pane):
            self.split.addWidget(widget)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([170, 520, 500])
        under = set_margins(QHBoxLayout(), 0, M)
        under.addWidget(self.room)
        under.addWidget(self.make_room)
        under.addStretch(1)
        under.addWidget(self.test)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split, 1)
        layout.addLayout(under)
        # Enter in the search field must not press anything.
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def _connect(self) -> None:
        self.kinds.currentRowChanged.connect(lambda row: self.list.set_scope(SCOPES[row]))
        self.list.picked.connect(self._picked)
        self.list.replace_wanted.connect(self._replace)
        self.pane.edited.connect(self._changed)
        self.pane.follow.connect(self.follow)
        self.add.clicked.connect(self._add_line)
        self.remove.clicked.connect(self._remove_line)
        self.make_room.clicked.connect(self._make_room)
        self.test.clicked.connect(lambda: self.test_wanted.emit(self.pane.ref))
        for key, wanted in (
            (QKeySequence.StandardKey.Undo, self._undo),
            (QKeySequence.StandardKey.Redo, self.redo_wanted),
        ):
            QShortcut(key, self).activated.connect(wanted)
        self.pane.undo_wanted.connect(self._undo)
        self.pane.redo_wanted.connect(self.redo_wanted)
        find = QShortcut(QKeySequence.StandardKey.Find, self)
        find.activated.connect(self.list.search.setFocus)

    # Showing

    def show_text(self, ref: TextRef) -> None:
        row = SCOPES.index(kind_of(ref))
        if self.list.model.index_of(ref).isValid() or self.kinds.currentRow() == row:
            self.list.show_text(ref)
            return
        self.kinds.setCurrentRow(row)
        self.list.show_text(ref)

    def refresh(self) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        self.list.refresh()
        self._picked(self.list.current)

    def _picked(self, ref: TextRef | None) -> None:
        self._texts.session.end_merge()
        self.pane.load(ref)
        self._update()

    def _update(self) -> None:
        ref = self.pane.ref
        on_map = ref is not None and ref.table == MAP_LINES
        self.add.setVisible(on_map)
        self.remove.setVisible(on_map)
        if on_map:
            only = not self._texts.exists(TextRef(MAP_LINES, ref.index, 1))
            self.remove.setEnabled(not only)
            self.remove.setToolTip(
                "A map needs at least one line" if only
                else "Only the last line of a map can be removed. The others would get new numbers"
            )  # fmt: skip
            name = self._texts.maps.name(ref.index)
            self.add.setToolTip(f"Add a line for {name}. A character can say it.")
        dialogue = ref is not None and kind_of(ref).pages
        playable = dialogue and (not on_map or self._texts.maps.is_used(ref.index))
        self.test.setEnabled(playable)
        self.test.setToolTip(
            "Start the game and show this text at once" if playable
            else "The game never uses this map" if on_map
            else "This only works for dialogue. To see other texts, start a test on a map."
        )  # fmt: skip
        self._show_room()

    def _show_room(self) -> None:
        use = self._texts.room(self.pane.ref) if self.pane.ref else None
        full = use is not None and use.free < 0
        self.room.setVisible(use is not None)
        self.room.setText(f"{use.name}: {left_over(use)}" if use else "")
        mark(self.room, role="error" if full else "hint")
        self.make_room.setVisible(full and not self._texts.session.expanded)

    # Changing

    def _changed(self) -> None:
        self.list.repaint_rows()
        self._show_room()
        self._timer.start()

    def _done(self) -> None:
        """After a change that is finished at once."""
        self._timer.stop()
        self.refresh()
        self.edited.emit()

    def finish_typing(self) -> None:
        """Tell the other windows now about what was typed last."""
        if self._timer.isActive():
            self._timer.stop()
            self.edited.emit()

    def _undo(self) -> None:
        """A text with a mistake is not in the project, so it goes back first."""
        if self.pane.drafts.pop(self.pane.ref, None) is None:
            self.undo_wanted.emit()
        else:
            self.pane.load(self.pane.ref)

    def _add_line(self) -> None:
        try:
            ref = self._texts.add_line(self.pane.ref.index)
        except DataError as error:
            self._say("The line cannot be added.", str(error))
            return
        self._done()
        self.show_text(ref)
        self.pane.field.selectAll()
        self.pane.field.setFocus()

    def _remove_line(self) -> None:
        number = self.pane.ref.index
        last = max(ref for ref in self._texts.refs(KINDS[0]) if ref.index == number)
        used = [use.text for use in self.pane.uses_of(last)]
        if used and not self._may_remove(last, used):
            return
        self.pane.drafts.pop(last, None)
        self._texts.remove_last_line(number)
        self._done()
        self.show_text(TextRef(MAP_LINES, number, last.line - 1))

    def _may_remove(self, ref: TextRef, used: list[str]) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", "", parent=self)
        box.setText(f"Something still says this line: {self._texts.title(ref)}.")
        box.setInformativeText(_some(used))
        delete = box.addButton("Delete the line", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is delete

    def _replace(self, everywhere: bool) -> None:
        refs = list(self.list.model.refs) if everywhere else [self.pane.ref]
        self._texts.session.end_merge()
        drafts = self.pane.drafts
        result = replace_all(self._texts, refs, self.list.query, self.list.new.text(), drafts)
        for ref in result.changed:
            drafts.pop(ref, None)
        drafts |= result.drafts
        row = self.list.view.currentIndex().row()
        self._done()
        if not everywhere and result.changed and self.pane.ref not in (refs[0], None):
            # The changed text has left the list, so the next one is in its place.
            self.list.select(self.list.model.refs[min(row, len(self.list.model.refs) - 1)])
        if everywhere:
            self._report(result)
        elif result.failed:
            self._say("This text was not changed.", result.failed[0][1])

    def _report(self, result) -> None:
        count, texts = result.count, len(result.changed) + len(result.drafts)
        text = (
            f"Replaced {count} time{'s' * (count != 1)} in {texts} text{'s' * (texts != 1)}."
            if count
            else "Nothing was replaced."
        )
        more = []
        if result.drafts:
            names = [self._texts.title(ref) for ref in result.drafts]
            more.append(f"These have a mistake and are not saved in the project:\n{_some(names)}")
        if result.failed:
            names = [f"{self._texts.title(ref)}: {why}" for ref, why in result.failed]
            more.append(f"These could not be changed:\n{_some(names)}")
        self._say(text, "\n\n".join(more))

    def _say(self, text: str, more: str = "") -> None:
        box = QMessageBox(QMessageBox.Icon.Information, "FF4Workshop", text, parent=self)
        box.setInformativeText(more)
        box.exec()

    def _make_room(self) -> None:
        if make_room(self, self._texts.session):
            self._done()

    # Closing

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self.may_close():
            event.ignore()
            return
        self.pane.drafts.clear()
        self.finish_typing()
        self._state.save(self, [self.split])
        event.accept()

    def may_close(self) -> bool:
        drafts = [ref for ref in self.pane.drafts if self._texts.exists(ref)]
        if not drafts:
            return True
        box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", "", parent=self)
        box.setText("Some texts have a mistake and are not saved in the project.")
        box.setInformativeText(_some([self._texts.title(ref) for ref in drafts]))
        back = box.addButton("Keep editing", QMessageBox.ButtonRole.RejectRole)
        box.addButton("Discard them and close", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(back)
        box.exec()
        if box.clickedButton() is back:
            self.show_text(drafts[0])
            return False
        return True


def _some(names: list[str]) -> str:
    more = f"\nand {len(names) - _SHOWN} more" if len(names) > _SHOWN else ""
    return "\n".join(names[:_SHOWN]) + more
