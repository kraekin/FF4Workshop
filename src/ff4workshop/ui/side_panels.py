"""Parts of the two stacked panels on the right: lists of things, and details."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFormLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import Chest, Door, EventTrigger, GameTrigger, MapObject, Npc
from ff4workshop.services.details import Details, title_of
from ff4workshop.services.events import Script
from ff4workshop.services.maps import Maps
from ff4workshop.services.tiles import TILE_COUNT
from ff4workshop.ui.kit import COLORS, L, S, mark, set_margins

_DATA = Qt.ItemDataRole.UserRole
_COLUMNS = 8
_ROWS = TILE_COUNT // _COLUMNS
_KINDS = (
    (Chest, "Chests"),
    (Door, "Doors and exits"),
    (EventTrigger, "Events"),
    (Npc, "Characters"),
)
_RUNS = (
    (EventTrigger, "Stepping on a tile"),
    (Npc, "Talking to someone"),
    (GameTrigger, "Run by the game itself"),
)


class ObjectList(QTreeWidget):
    picked = Signal(object)

    def __init__(self) -> None:
        super().__init__(headerHidden=True, indentation=14, uniformRowHeights=True)
        self.setColumnCount(2)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.currentItemChanged.connect(self._changed)

    def load(self, maps: Maps, objects: tuple[MapObject, ...]) -> None:
        self.blockSignals(True)
        self.clear()
        for kind, name in _KINDS:
            found = [item for item in objects if isinstance(item, kind)]
            group = QTreeWidgetItem(self, [name, str(len(found))])
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            for column in range(2):
                group.setForeground(column, QColor(COLORS["text_dim"]))
            for item in found:
                _add(group, title_of(maps, item), item)
            group.setExpanded(True)
        self.blockSignals(False)

    def select(self, target: MapObject | None) -> None:
        _select(self, target)

    def show_place(self, x: int, y: int) -> None:
        """Write another position next to the selected thing."""
        if row := self.currentItem():
            row.setText(1, f"{x}, {y}")

    def _changed(self, item: QTreeWidgetItem | None) -> None:
        if item and item.data(0, _DATA) is not None:
            self.picked.emit(item.data(0, _DATA))


class ScriptList(QTreeWidget):
    picked = Signal(object)

    def __init__(self) -> None:
        super().__init__(headerHidden=True, indentation=14, uniformRowHeights=True)
        self.setColumnCount(2)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.currentItemChanged.connect(self._changed)

    def load(self, scripts: list[Script]) -> None:
        self.blockSignals(True)
        self.clear()
        for kind, name in _RUNS:
            found = [script for script in scripts if isinstance(script.source, kind)]
            if not found and kind is GameTrigger:
                continue
            group = QTreeWidgetItem(self, [name, str(len(found))])
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            for column in range(2):
                group.setForeground(column, QColor(COLORS["text_dim"]))
            for script in found:
                row = _add(group, script.name, script.source)
                row.setData(1, _DATA, script)
            group.setExpanded(True)
        self.blockSignals(False)

    def select(self, target: MapObject | None) -> None:
        _select(self, target)

    def _changed(self, item: QTreeWidgetItem | None) -> None:
        script = item.data(1, _DATA) if item else None
        if script is not None:
            self.picked.emit(script)


def _add(group: QTreeWidgetItem, text: str, item: MapObject | GameTrigger) -> QTreeWidgetItem:
    place = "" if isinstance(item, GameTrigger) else f"{item.x}, {item.y}"
    row = QTreeWidgetItem(group, [text, place])
    row.setData(0, _DATA, item)
    row.setToolTip(0, text)
    row.setForeground(1, QColor(COLORS["text_dim"]))
    return row


def _select(tree: QTreeWidget, target: MapObject | GameTrigger | None) -> None:
    """Select the row for an object, without announcing it."""
    tree.blockSignals(True)
    tree.setCurrentItem(None)
    for i in range(tree.topLevelItemCount()):
        group = tree.topLevelItem(i)
        for j in range(group.childCount()):
            if target is not None and group.child(j).data(0, _DATA) == target:
                tree.setCurrentItem(group.child(j))
                tree.scrollToItem(group.child(j))
    tree.blockSignals(False)


class DetailsPanel(QScrollArea):
    """Shows what is selected in Objects and Events mode."""

    follow = Signal(int, int, int)

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def show_details(self, details: Details) -> None:
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(L, L, L, L)
        layout.setSpacing(L)
        heading = QLabel(details.title, wordWrap=True)
        heading.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(mark(heading, role="heading"))
        layout.addWidget(form_of(details.rows))
        if details.target:
            button = QPushButton("Open that map")
            button.setToolTip("You can also double-click the door on the map")
            button.clicked.connect(lambda: self.follow.emit(*details.target))
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        if details.technical:
            technical = Technical()
            technical.set_rows(details.technical)
            layout.addWidget(technical)
        layout.addStretch(1)
        # The old page may hold the button that was just clicked, so it goes a little later.
        old = self.takeWidget()
        if old:
            old.deleteLater()
        self.setWidget(body)


class Technical(QWidget):
    """Numbers and bytes, folded away until someone wants them."""

    is_open = False

    def __init__(self) -> None:
        super().__init__()
        self._toggle = QToolButton(text="Technical details", checkable=True, autoRaise=True)
        self._toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._toggle.toggled.connect(self._switch)
        self._body = set_margins(QVBoxLayout(self), 0, L)
        self._body.addWidget(self._toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self._form: QWidget | None = None
        self._toggle.setChecked(Technical.is_open)
        self._switch(Technical.is_open)

    def set_rows(self, rows: tuple[tuple[str, str], ...]) -> None:
        if self._form:
            self._form.hide()
            self._form.deleteLater()
        self._form = form_of(rows, dim=True)
        self._form.setVisible(self._toggle.isChecked())
        self._body.addWidget(self._form)

    def _switch(self, on: bool) -> None:
        Technical.is_open = on
        self._toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        if self._form:
            self._form.setVisible(on)


def form_of(rows: tuple[tuple[str, str], ...], dim: bool = False) -> QWidget:
    widget = QWidget()
    form = QFormLayout(widget)
    form.setContentsMargins(0, 0, 0, 0)
    form.setHorizontalSpacing(L)
    form.setVerticalSpacing(S + 2)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    for name, value in rows:
        label = mark(QLabel(name), role="hint")
        text = QLabel(value, wordWrap=True)
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if dim:
            mark(text, role="hint")
        form.addRow(label, text)
    return widget
