"""Making a tileset, colours or a sprite of one's own, and naming and deleting them."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import (
    COLOURS,
    SPRITE,
    TILESET,
    OwnGraphics,
    has_own_graphics,
)
from ff4workshop.services.own_sprites import events_with
from ff4workshop.services.sprites import placed
from ff4workshop.ui.kit import XL, L, M, S, mark, set_margins


@dataclass(frozen=True)
class _Words:
    word: str
    what_for: str
    name: Callable[[Maps, int], str]
    user_name: Callable[[Maps, int], str]
    it: str = "it"
    user: str = "map"
    having: str = "with"
    page: str = "on the Map page"


_WORDS = {
    TILESET: _Words(
        "tileset",
        "Give this map a tileset of its own. You can change its tiles and graphics, and "
        "maps with the original stay as they are.",
        Maps.tileset_name, Maps.name,
    ),
    COLOURS: _Words(
        "colours", "Give this map colours of its own, so that no other map changes with them.",
        Maps.colours_name, Maps.name, it="them",
    ),
    SPRITE: _Words(
        "sprite",
        "Give this character a sprite of its own. You can draw on it, and everyone else with "
        "the original stays as they are.",
        lambda maps, number: maps.labels.sprite(number), Maps.npc_name,
        user="character", having="that looks like", page='under "Looks like" of a character',
    ),
}  # fmt: skip
LARGER = (
    "Own tilesets, colours and sprites need the 3 MB ROM, so the ROM you export will have that "
    "size. Nothing else changes in the game."
)


Choices = list[tuple[str, list[int]]]
"""Which maps or characters can get a copy, with a text for each."""


class CopyDialog(QDialog):
    """Asks for a name, and which maps or characters get the copy."""

    def __init__(
        self, parent: QWidget, what: str, name: str, choices: Choices, first: bool
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Make your own {_WORDS[what].word}")
        layout = set_margins(QVBoxLayout(self), XL, L)
        form = set_margins(QFormLayout(), 0, M)
        form.setHorizontalSpacing(L)
        self.name = QLineEdit(f"{name} (own)")
        self.name.selectAll()
        form.addRow("Name", self.name)
        layout.addLayout(form)
        self._group = QButtonGroup(self)
        self._choices = choices
        self.buttons = [QRadioButton(text) for text, _ in choices]
        column = set_margins(QVBoxLayout(), 0, S)
        for number, button in enumerate(self.buttons):
            self._group.addButton(button, number)
            column.addWidget(button)
            button.setVisible(len(choices) > 1)
        self.buttons[0].setChecked(True)
        layout.addLayout(column)
        self.empty = QCheckBox("Start with an empty picture")
        self.empty.setToolTip("To draw everything yourself. It walks in all four directions")
        self.empty.setVisible(what == SPRITE)
        layout.addWidget(self.empty)
        if first:
            layout.addWidget(mark(QLabel(LARGER, wordWrap=True), role="hint"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.make = buttons.addButton("Make a copy", QDialogButtonBox.ButtonRole.AcceptRole)
        self.empty.toggled.connect(
            lambda on: self.make.setText("Make an empty one" if on else "Make a copy")
        )
        self.make.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name.textChanged.connect(lambda text: self.make.setEnabled(bool(text.strip())))
        self.setMinimumWidth(420)

    @property
    def users(self) -> list[int]:
        """The maps or characters that get the copy."""
        return self._choices[self._group.checkedId()][1]


class OwnButton(QPushButton):
    """Makes a copy of a tileset, colours or a sprite. For an own one it opens a menu."""

    def __init__(
        self, what: str, apply: Callable[[Callable[[], int]], None],
        text: str = "Make my own copy...",
    ) -> None:  # fmt: skip
        """Apply does the work, which returns the number of what there is afterwards."""
        super().__init__()
        self._what, self._apply, self._text = what, apply, text
        self._maps: Maps | None = None
        self._own: OwnGraphics | None = None
        self._number = 0
        self._place: object = None
        self._here: int | None = None
        self._by_name = False
        self.choices = QMenu(self)
        self.rename = self.choices.addAction("Rename...", self._rename)
        self.make = self.choices.addAction("Make another copy...", self._make)
        self.remove = self.choices.addAction("Delete...", self._remove)
        self.clicked.connect(self._start)

    def load(
        self, maps: Maps, number: int, place: object, here: int | None, by_name: bool = False
    ) -> None:
        """Place is what undo shows, and here the open map or character. On another page than
        theirs, it is called by its name, and a copy does not need to have a map."""
        self._maps, self._number, self._place, self._here = maps, number, place, here
        self._by_name = by_name
        self._own = OwnGraphics(maps.session)
        own, why = self._own.is_own(self._what, number), self._own.why_full(self._what)
        self.setMenu(self.choices if own else None)
        self.setText(f"Your {self._words.word}" if own else self._text)
        self.setEnabled(own or not why)
        self.setToolTip("" if own else why or self._words.what_for)
        self.make.setEnabled(not why)

    def _start(self) -> None:
        if not self._own.is_own(self._what, self._number):
            self._make()

    @property
    def _words(self) -> _Words:
        return _WORDS[self._what]

    @property
    def _name(self) -> str:
        return self._words.name(self._maps, self._number)

    def _users(self) -> list[int]:
        """What would change too. Empty maps and characters without a map do not count."""
        found = self._own.users_of(self._what, self._number)
        if self._what == SPRITE:
            return sorted({*found} & {*placed(self._maps)})
        return [number for number in found if self._maps.is_used(number)]

    def _choices(self) -> Choices:
        users, here, words = self._users(), self._here, self._words
        it, user = words.it, words.user
        found: Choices = []
        if not self._by_name:
            found.append((f"Only this {user} gets &{it}", [here]))
        else:
            if here in users:
                name = words.user_name(self._maps, here).replace("&", "&&")
                found.append((f"Only {name} gets &{it}", [here]))
            found.append((f"&No {user} yet. You can choose it {words.page} later", []))
        if len(users) > (here in users):
            count = f"All {len(users)} {user}s" if len(users) > 1 else f"The only {user}"
            having = words.having.replace("looks", "look") if len(users) > 1 else words.having
            get = "get" if len(users) > 1 else "gets"
            found.append((f"&{count} {having} {self._name} {get} {it}", users))
        return found

    def _make(self) -> None:
        first = not has_own_graphics(self._maps.session)
        dialog = CopyDialog(self.window(), self._what, self._name, self._choices(), first)
        if dialog.exec():
            name, users, empty = dialog.name.text(), dialog.users, dialog.empty.isChecked()
            what, number, place = self._what, self._number, self._place
            self._apply(lambda: self._own.copy(what, number, name, users, place, empty))

    def _rename(self) -> None:
        name, ok = QInputDialog.getText(self.window(), "Rename", "Name", text=self._name)
        if ok and name.strip():
            self._apply(lambda: self._own.rename(self._what, self._number, name, self._place))

    def _remove(self) -> None:
        like, users = self._own.like(self._what, self._number), len(self._users())
        words, back = self._words, self._words.name(self._maps, like)
        box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", "", parent=self.window())
        box.setText(f"Delete {self._name}?")
        others = users - 1
        if self._by_name:
            who = f"{users} {words.user}s get" if users > 1 else f"One {words.user} gets"
        else:
            who = f"This {words.user} and {others} other{'s' * (others != 1)} get" if others else ""
        # One that began empty was never another one.
        empty = self._own.began_empty(self._what, self._number)
        last = "instead" if empty else "back"
        text = f"{who or f'This {words.user} gets'} {back} {last}." if users else ""
        text = text or f"No {words.user} uses it."
        if self._what == SPRITE and (events := events_with(self._maps.session, self._number)):
            text += f" {events} event{'s' * (events > 1)} will show {back} too."
        box.setInformativeText(f"{text} You can undo this.")
        delete = box.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is delete:
            self._apply(lambda: self._own.delete(self._what, self._number, self._place))
