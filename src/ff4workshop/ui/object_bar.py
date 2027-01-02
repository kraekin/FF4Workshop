"""The second toolbar in Objects mode: adding, copying and deleting things."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QLabel, QToolBar, QWidget

from ff4workshop.model.maps import Chest, Door, EventTrigger, Npc
from ff4workshop.ui.kit import M
from ff4workshop.ui.object_tools import ObjectTools

_ADD = (
    (Chest, "Chest", "Add a chest with an item or GP"),
    (Door, "Door", "Add a door or exit, and choose where it leads"),
    (EventTrigger, "Event", "Add a tile that runs an event when stepped on"),
    (Npc, "Character", "Add someone to talk to"),
)


class ObjectBar(QToolBar):
    def __init__(self, tools: ObjectTools, parent: QWidget) -> None:
        super().__init__("Objects", parent)
        self._tools = tools
        self._active = False
        self.setObjectName("object_toolbar")
        self.setMovable(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        label = QLabel("Add:")
        label.setProperty("role", "bar")
        label.setContentsMargins(M, 0, M, 0)
        self.addWidget(label)
        self.add: dict[type, QAction] = {}
        self._tips: dict[type, str] = {}
        for kind, name, tip in _ADD:
            action = self.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda on, kind=kind: tools.arm(kind if on else None))
            self.add[kind], self._tips[kind] = action, tip
        self.addSeparator()
        keys = QKeySequence.StandardKey
        self.copy = self._action("Copy", keys.Copy, tools.copy)
        self.paste = self._action("Paste", keys.Paste, tools.paste)
        self.delete = self._action("Delete", keys.Delete, tools.delete)
        self.all = QAction("Select &all", self)
        self.all.setShortcut(keys.SelectAll)
        self.all.triggered.connect(lambda: tools.choose_all())
        parent.addAction(self.all)
        self._escape = QAction(self)
        self._escape.setShortcut("Esc")
        self._escape.triggered.connect(lambda: tools.cancel())
        parent.addAction(self._escape)
        tools.changed.connect(self.refresh)
        self.set_active(False)

    def _action(self, text: str, key, slot) -> QAction:
        action = self.addAction(text)
        action.setShortcut(key)
        action.triggered.connect(lambda: slot())
        return action

    @property
    def edit_actions(self) -> list[QAction]:
        return [self.copy, self.paste, self.delete, self.all]

    def set_active(self, on: bool) -> None:
        """Only in Objects mode, so that its keys do nothing elsewhere."""
        self._active = on
        self.setVisible(on)
        for action in self.edit_actions:
            action.setVisible(on)
        self.refresh()

    def refresh(self) -> None:
        tools, on = self._tools, self._active
        usable = on and tools.usable
        for kind, action in self.add.items():
            action.setChecked(tools.placing is kind)
            why = tools.why_not(kind)
            action.setEnabled(on and not why)
            action.setToolTip(why or self._tips[kind])
        chosen = on and bool(tools.chosen)
        self.all.setEnabled(usable)
        for action, verb, key in (
            (self.copy, "Copy", "Ctrl+C"), (self.delete, "Delete", "Del"),
        ):  # fmt: skip
            action.setEnabled(chosen)
            action.setToolTip(f"{verb} ({key})" if chosen else "Click something on the map first")
        self.paste.setEnabled(usable and tools.clipboard is not None)
        self.paste.setToolTip(
            "Paste on the tile you clicked last (Ctrl+V)"
            if tools.clipboard
            else "Copy something first"
        )
        self._escape.setEnabled(on)
