"""The second toolbar: drawing tools, the layer to paint on, copy and paste."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QCheckBox, QLabel, QToolBar, QWidget

from ff4workshop.services.painting import LAYER1, LAYER2
from ff4workshop.ui.kit import S
from ff4workshop.ui.painter import Painter
from ff4workshop.ui.tools import Tool

_TOOLS = (
    (
        Tool.SELECT,
        "S",
        "Drag to select an area, then drag it to move it. Click a tile to see what it does",
    ),
    (Tool.PENCIL, "P", "Paint with the chosen tiles"),
    (Tool.RECTANGLE, "R", "Drag to fill a rectangle"),
    (Tool.FILL, "F", "Fill connected tiles that are the same. With Shift, all of them"),
    (Tool.ROOM, "O", "Drag to paint a room with its walls. Choose which on the Rooms page"),
    (Tool.PICK, "I", "Take a tile from the map. A right-click does this with any tool"),
)


class PaintBar(QToolBar):
    def __init__(self, painter: Painter, parent: QWidget) -> None:
        super().__init__("Drawing", parent)
        self._painter = painter
        self.setObjectName("paint_toolbar")
        self.setMovable(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        tools = QActionGroup(self)
        self.tools: dict[Tool, QAction] = {}
        for tool, key, tip in _TOOLS:
            action = self._add(tool.value, key, tip, lambda tool=tool: painter.set_tool(tool))
            action.setCheckable(True)
            tools.addAction(action)
            self.tools[tool] = action
        self.addSeparator()
        label = QLabel("Paint on:")
        label.setProperty("role", "bar")
        label.setContentsMargins(S, 0, S, 0)
        self.addWidget(label)
        layers = QActionGroup(self)
        self.layers: dict[int, QAction] = {}
        for layer, name in ((LAYER1, "Layer 1"), (LAYER2, "Layer 2")):
            action = self._add(
                name, "", f"Paint and copy on {name.lower()} (L switches)",
                lambda layer=layer: painter.set_layer(layer),
            )  # fmt: skip
            action.setCheckable(True)
            layers.addAction(action)
            self.layers[layer] = action
        self._layer2_tip = self.layers[LAYER2].toolTip()
        self.addSeparator()
        self.copy = self._add("Copy", QKeySequence.StandardKey.Copy, "", painter.copy)
        self.paste = self._add("Paste", QKeySequence.StandardKey.Paste, "", painter.paste)
        self.deselect = self._add("Deselect", "Ctrl+D", "", painter.deselect)
        self.both = QCheckBox("Both layers")
        self.both.setToolTip("Copy, and save stamps, from both layers at once")
        self.both.toggled.connect(self._set_both)
        self.addWidget(self.both)
        self.others = [
            self._hidden("L", lambda: painter.set_layer(1 - painter.layer)),
            self._hidden("Esc", painter.escape),
        ]
        self.cut = self._hidden(QKeySequence.StandardKey.Cut, painter.cut)
        self.cut.setText("Cut")
        self.clear = self._hidden("Del", painter.clear)
        self.clear.setText("Clear")
        self.select_all = self._hidden(QKeySequence.StandardKey.SelectAll, painter.select_all)
        self.select_all.setText("Select &all")
        self.others.append(self.select_all)
        painter.changed.connect(self.refresh)
        self.refresh()

    def _add(self, text: str, key, tip: str, slot) -> QAction:
        action = self.addAction(text)
        if key:
            action.setShortcut(key)
        if tip:
            action.setToolTip(f"{tip} ({key})" if isinstance(key, str) and key else tip)
        action.triggered.connect(lambda: slot())
        return action

    def _hidden(self, key, slot) -> QAction:
        """A shortcut without a button."""
        action = QAction(self)
        action.setShortcut(key)
        action.triggered.connect(lambda: slot())
        self.parentWidget().addAction(action)
        return action

    @property
    def edit_actions(self) -> list[QAction]:
        return [self.cut, self.copy, self.paste, self.clear, self.select_all, self.deselect]

    @property
    def menu_actions(self) -> list[QAction]:
        """What the right-click menu of the map has for the selected tiles."""
        return [self.cut, self.copy, self.clear]

    def set_active(self, on: bool) -> None:
        """Only in Tiles mode, so that its keys do nothing elsewhere."""
        self.setVisible(on)
        for action in self.edit_actions:
            action.setVisible(on)
        self._active = on
        self.refresh()

    _active = False

    def _set_both(self, on: bool) -> None:
        self._painter.both = on

    def refresh(self) -> None:
        painter, on = self._painter, self._active
        self.tools[painter.tool].setChecked(True)
        for action in (*self.tools.values(), *self.layers.values(), *self.others):
            action.setEnabled(on)
        self.layers[painter.active].setChecked(True)
        self.layers[LAYER2].setEnabled(on and not painter.one_layer)
        self.layers[LAYER2].setToolTip(
            "World maps have one layer" if painter.on_world
            else "This map has no layer 2" if painter.one_layer
            else self._layer2_tip
        )  # fmt: skip
        self.both.setEnabled(on and not painter.one_layer)
        self.select_all.setEnabled(on and painter.usable)
        selected = painter.selection is not None
        for action in (self.cut, self.clear, self.copy):
            action.setEnabled(on and selected)
        self.copy.setToolTip("Copy (Ctrl+C)" if selected else "Select part of the map first")
        self.paste.setEnabled(on and painter.usable and painter.clipboard is not None)
        if on and not painter.usable:
            self.paste.setToolTip("This map is empty")
        elif not painter.clipboard:
            self.paste.setToolTip("Copy something first")
        elif painter.placing:
            self.paste.setToolTip("Click the map to put the copied tiles there (Ctrl+V)")
        elif painter.pastes_in_place:
            self.paste.setToolTip("Paste into the selected area (Ctrl+V)")
        else:
            self.paste.setToolTip("Put what you copied somewhere else (Ctrl+V)")
        self.deselect.setEnabled(on and selected)
        self.deselect.setToolTip(
            "Select nothing (Ctrl+D or Esc)" if selected else "Nothing is selected"
        )
