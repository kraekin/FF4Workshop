"""The buttons of the graphics window: the tools beside the picture, and the bars above it."""

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolBar,
    QToolButton,
    QWidget,
)

from ff4workshop.ui.icons import icon
from ff4workshop.ui.kit import M, S, mark, set_margins
from ff4workshop.ui.pixel_tools import BRUSHES, PixelTools, Tool

_TOOLS = (
    (Tool.SELECT, "select", "S", "Drag around a part, then move it, copy it or turn it. "
     "Ctrl takes whole 8 by 8 pieces. On map tiles, click a tile, and Ctrl+click more"),
    (Tool.PENCIL, "pencil", "B", "Draw with the chosen colour"),
    (Tool.ERASER, "eraser", "E", "Make pixels see-through"),
    (Tool.LINE, "line", "L", "Shift keeps it straight"),
    (Tool.RECTANGLE, "rectangle", "R", "Shift makes it a square"),
    (Tool.ELLIPSE, "ellipse", "O", "Shift makes it a circle"),
    (Tool.FILL, "fill", "F", "Fill everything of one colour that is connected"),
    (Tool.REPLACE, "replace", "H", "Give every pixel of the clicked colour the chosen one"),
    (Tool.PICK, "pick", "I", "Choose the colour you click. "
     "The right button does it with every tool"),
    (Tool.ROW, "row", "C", ""),
)  # fmt: skip
SIZES = (1, 2, 3, 4, 6, 8)
_ICON = QSize(18, 18)
FIT = "Fit"


def _button(action: QAction) -> QToolButton:
    button = QToolButton()
    button.setDefaultAction(action)
    button.setIconSize(_ICON)
    return button


def _menu_button(name: str, actions: list[QAction | None], holder: QWidget) -> QToolButton:
    button, menu = QToolButton(text=name), QMenu(holder)
    for action in actions:
        menu.addSeparator() if action is None else menu.addAction(action)
    menu.setToolTipsVisible(True)
    button.setMenu(menu)
    button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    return button


class PictureActions(QWidget):
    """Every action of the window. They work with their keys even if a button is hidden."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.hide()
        self._window = window
        keys = QKeySequence.StandardKey
        self.back = self._make("Back", "Alt+Left", "back", "The last picture you had open")
        self.forward = self._make("Forward", "Alt+Right", "forward", "The next picture again")
        self.one = self._make("One at a time", "T", "one", checkable=True)
        self.new_tile = self._make("New tile", "N", "new")
        self.grid = self._make(
            "Grid", "G", "grid", "Lines around pixels, pieces and tiles", checkable=True
        )
        self.filled = self._make("Filled", "", "", "Fill the inside of the shape", checkable=True)
        self.mirror_x = self._make(
            "Draw mirrored left and right", "M", "mirror_x",
            "Everything you draw also appears on the other side", checkable=True,
        )  # fmt: skip
        self.mirror_y = self._make(
            "Draw mirrored top and bottom", "Shift+M", "mirror_y",
            "Everything you draw also appears on the other side", checkable=True,
        )  # fmt: skip
        self.flip_x = self._make("Flip left to right", "Ctrl+H", "flip_x")
        self.flip_y = self._make("Flip upside down", "Ctrl+Shift+H", "flip_y")
        self.turn = self._make("Turn to the right", "Ctrl+R", "turn")
        self.cut = self._make("Cut", keys.Cut)
        self.copy = self._make("Copy", keys.Copy)
        self.paste = self._make("Paste", keys.Paste)
        self.paste.setToolTip("Keeps its look: each pixel gets the nearest colour there is")
        self.paste_numbers = self._make("Paste in the colours that are here", "Ctrl+Shift+V")
        self.paste_numbers.setToolTip(
            "Keeps the number of each colour, such as for a pose of a character in other colours"
        )
        self.behind = self._make(
            "Parts show what is behind them", "", "", "See-through pixels of a part you move or "
            "paste keep what was there. Without this, they make holes", checkable=True,
        )  # fmt: skip
        self.behind.setChecked(True)
        self.delete = self._make("Erase the selected part", keys.Delete)
        self.all = self._make("Select all", keys.SelectAll)
        self.nothing = self._make("Deselect", "Ctrl+D")
        self.export = self._make("Export PNG...", "Ctrl+E")
        self.import_ = self._make("Import an image...", "Ctrl+I")
        self.outside = self._make("Edit in another program", "Ctrl+Shift+E")
        self.outside.setToolTip("Each time you save there, the picture here changes too")
        self.program = self._make("Choose the other program...", "")
        self.restore_part = self._make("Restore this part", "")
        self.restore = self._make("Restore the whole picture", "")
        self.restore.setToolTip("Draw everything on this page as in the original game")
        self.smaller = self._make("Smaller brush", "[")
        self.larger = self._make("Larger brush", "]")

    def _make(
        self, name: str, key, picture: str = "", tip: str = "", checkable: bool = False
    ) -> QAction:
        action = QAction(name, self._window, checkable=checkable)
        action.setShortcut(key)
        if picture:
            action.setIcon(icon(picture))
        self.explain(action, tip)
        self._window.addAction(action)
        return action

    @staticmethod
    def explain(action: QAction, tip: str = "") -> None:
        """The name and key of an action, with more to know about it or why it is off."""
        key = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        name = f"{action.text().rstrip('.')} ({key})" if key else action.text().rstrip(".")
        action.setToolTip(f"{name}. {tip}" if tip else name)


class ToolColumn(QToolBar):
    def __init__(self, tools: PixelTools, window: QWidget) -> None:
        super().__init__()
        self.setOrientation(Qt.Orientation.Vertical)
        self.setMovable(False)
        self.setIconSize(_ICON)
        self._group = QActionGroup(self)
        self.actions_: dict[Tool, QAction] = {}
        for tool, picture, key, tip in _TOOLS:
            action = QAction(icon(picture), tool.value, self, checkable=True)
            action.setShortcut(key)
            PictureActions.explain(action, tip)
            action.triggered.connect(lambda _, tool=tool: tools.set_tool(tool))
            window.addAction(action)
            self._group.addAction(action)
            self.addAction(action)
            self.actions_[tool] = action
        self._tools = tools
        tools.changed.connect(self._show)
        self._show()

    def _show(self) -> None:
        self.actions_[self._tools.tool].setChecked(True)


class TopBar(QWidget):
    """Which part of the page is shown, and menus for all that is done with it."""

    view_chosen = Signal(int)

    def __init__(self, actions: PictureActions) -> None:
        super().__init__()
        self.view = QComboBox(toolTip="As the game shows it, or the pieces it is made of")
        self.view.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.view.activated.connect(self.view_chosen)
        one = _button(actions.one)
        one.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.new_tile = _button(actions.new_tile)
        self.new_tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        a = actions
        self.edit = _menu_button("Edit", [
            a.cut, a.copy, a.paste, a.paste_numbers, a.delete, None,
            a.all, a.nothing, a.behind, None,
            a.flip_x, a.flip_y, a.turn,
        ], self)  # fmt: skip
        self.file = _menu_button("File", [a.export, a.import_, None, a.outside, a.program], self)
        self.restore = _menu_button("Restore", [a.restore_part, a.restore], self)
        row = set_margins(QHBoxLayout(self), 0, S)
        for widget in (_button(a.back), _button(a.forward)):
            row.addWidget(widget)
        row.addSpacing(S)
        row.addWidget(self.view)
        row.addWidget(one)
        row.addWidget(self.new_tile)
        row.addStretch(1)
        self.picture_only = [self.view, one, self.edit, self.file, self.restore]
        for button in (self.edit, self.file, self.restore):
            row.addWidget(button)

    def show_views(self, names: list[str], which: int) -> None:
        with QSignalBlocker(self.view):
            if names != [self.view.itemText(i) for i in range(self.view.count())]:
                self.view.clear()
                self.view.addItems(names)
            self.view.setCurrentIndex(which)
        for widget in self.picture_only:
            widget.setVisible(bool(names))
        self.view.setVisible(len(names) > 1)


class ToolBar(QWidget):
    """What the chosen tool can do, and how the picture is shown."""

    zoom_chosen = Signal(object)
    """A zoom, or None to fit the picture into the window."""

    def __init__(self, tools: PixelTools, actions: PictureActions, zooms: tuple) -> None:
        super().__init__()
        self._tools, self._actions, self._zooms = tools, actions, zooms
        self.size_ = QComboBox(toolTip="The size of the brush, in pixels ([ and ])")
        self.size_.addItems([str(size) for size in SIZES])
        self._size_word = mark(QLabel("Size"), role="hint")
        self.size_.activated.connect(lambda i: self._set_size(SIZES[i]))
        self.filled = _button(actions.filled)
        self.zoom = QComboBox(toolTip="Zoom (Ctrl+wheel on the picture)")
        self.zoom.addItems([FIT, *(f"{zoom * 100}%" for zoom in zooms)])
        self.zoom.activated.connect(lambda i: self.zoom_chosen.emit(zooms[i - 1] if i else None))
        row = set_margins(QHBoxLayout(self), 0, S)
        row.addWidget(self._size_word)
        row.addWidget(self.size_)
        row.addWidget(self.filled)
        row.addSpacing(M)
        for action in (actions.mirror_x, actions.mirror_y):
            row.addWidget(_button(action))
        row.addSpacing(M)
        for action in (actions.flip_x, actions.flip_y, actions.turn):
            row.addWidget(_button(action))
        row.addStretch(1)
        row.addWidget(_button(actions.grid))
        row.addWidget(self.zoom)
        actions.smaller.triggered.connect(lambda: self._step_size(-1))
        actions.larger.triggered.connect(lambda: self._step_size(1))
        actions.filled.toggled.connect(lambda on: setattr(tools, "filled", on))
        actions.mirror_x.toggled.connect(lambda on: setattr(tools, "sideways", on))
        actions.mirror_y.toggled.connect(lambda on: setattr(tools, "down", on))
        actions.behind.toggled.connect(tools.set_see_through)
        actions.flip_x.triggered.connect(lambda: tools.flip(True))
        actions.flip_y.triggered.connect(lambda: tools.flip(False))
        actions.turn.triggered.connect(lambda: tools.turn())
        actions.cut.triggered.connect(lambda: tools.cut())
        actions.copy.triggered.connect(lambda: tools.copy())
        actions.delete.triggered.connect(lambda: tools.delete())
        actions.all.triggered.connect(lambda: tools.select_all())
        actions.nothing.triggered.connect(lambda: tools.deselect())
        tools.changed.connect(self.show_state)
        self.show_state()

    def _set_size(self, size: int) -> None:
        self._tools.size = size
        self.size_.setCurrentIndex(SIZES.index(size))

    def _step_size(self, step: int) -> None:
        at = SIZES.index(self._tools.size) + step
        self._set_size(SIZES[min(max(at, 0), len(SIZES) - 1)])

    def show_zoom(self, zoom: float) -> None:
        self.zoom.setCurrentIndex(self._zooms.index(zoom) + 1)

    def show_state(self) -> None:
        """Turn things on and off after a change of the tool or the selection."""
        tools, actions = self._tools, self._actions
        sized = tools.tool in BRUSHES and tools.can_draw
        self.size_.setEnabled(sized)
        self._size_word.setEnabled(sized)
        self.filled.setVisible(tools.tool in (Tool.RECTANGLE, Tool.ELLIPSE))
        for action, quarter in ((actions.flip_x, False), (actions.flip_y, False),
                                (actions.turn, True)):  # fmt: skip
            why = tools.why_not_turn(quarter)
            action.setEnabled(not why)
            PictureActions.explain(action, why)
        for action in (actions.all, actions.paste, actions.paste_numbers, actions.mirror_x,
                       actions.mirror_y):  # fmt: skip
            action.setEnabled(tools.can_draw)
        for action in (actions.export, actions.import_, actions.outside):
            action.setEnabled(tools.has_picture)
        chosen = tools.selection is not None
        for action in (actions.cut, actions.copy, actions.delete, actions.nothing):
            action.setEnabled(chosen)
            PictureActions.explain(action, "" if chosen else "Select a part first")
