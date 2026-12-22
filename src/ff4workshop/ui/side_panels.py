"""The two stacked panels on the right: a list or tile palette, and details."""

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QFormLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import Chest, Door, EventTrigger, MapObject, Npc
from ff4workshop.services.details import Details, title_of
from ff4workshop.services.events import Script
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import Scene
from ff4workshop.services.tiles import TILE_COUNT
from ff4workshop.ui.kit import COLORS, L, M, S, mark, set_margins
from ff4workshop.ui.map_picture import colour_table, indexed_image

_DATA = Qt.ItemDataRole.UserRole
_COLUMNS = 8
_ROWS = TILE_COUNT // _COLUMNS
_KINDS = (
    (Chest, "Chests"),
    (Door, "Doors and exits"),
    (EventTrigger, "Events"),
    (Npc, "Characters"),
)


class TilePalette(QWidget):
    """All 128 tiles of the map's tileset."""

    picked = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._image: QImage | None = None
        self.selected: int | None = None
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setAccessibleName("Tile palette")

    def set_scene(self, scene: Scene) -> None:
        table = colour_table(scene.colours)
        sheet = QImage(_COLUMNS * 16, _ROWS * 16, QImage.Format.Format_ARGB32_Premultiplied)
        sheet.fill(QColor(*scene.colours[0]))
        painter = QPainter(sheet)
        for tile in range(TILE_COUNT):
            for part in (scene.tiles.behind, scene.tiles.front):
                image = indexed_image(b"".join(part[tile]), 16, 16, table)
                painter.drawImage(tile % _COLUMNS * 16, tile // _COLUMNS * 16, image)
        painter.end()
        self._image = sheet
        self.update()

    def select(self, tile: int | None) -> None:
        self.selected = tile
        self.update()

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return width // _COLUMNS * _ROWS

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_COLUMNS * 32, _ROWS * 32)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(_COLUMNS * 16, _ROWS * 16)

    def _size(self) -> int:
        return max(16, self.width() // _COLUMNS)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        size = self._size()
        x, y = int(event.position().x()) // size, int(event.position().y()) // size
        if 0 <= x < _COLUMNS and 0 <= y < _ROWS:
            self.picked.emit(y * _COLUMNS + x)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self._image:
            return
        size = self._size()
        painter = QPainter(self)
        painter.drawImage(QRect(0, 0, size * _COLUMNS, size * _ROWS), self._image)
        if self.selected is not None:
            x, y = self.selected % _COLUMNS * size, self.selected // _COLUMNS * size
            painter.setPen(QPen(QColor(0, 0, 0, 200), 1))
            painter.drawRect(x, y, size - 1, size - 1)
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawRect(x + 2, y + 2, size - 4, size - 4)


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
        for kind, name in ((EventTrigger, "Stepping on a tile"), (Npc, "Talking to someone")):
            found = [script for script in scripts if isinstance(script.source, kind)]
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


def _add(group: QTreeWidgetItem, text: str, item: MapObject) -> QTreeWidgetItem:
    row = QTreeWidgetItem(group, [text, f"{item.x}, {item.y}"])
    row.setData(0, _DATA, item)
    row.setToolTip(0, text)
    row.setForeground(1, QColor(COLORS["text_dim"]))
    return row


def _select(tree: QTreeWidget, target: MapObject | None) -> None:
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
    """Shows what is selected. Editing is added by later milestones."""

    follow = Signal(int, int, int)

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._technical_open = False

    def show_details(self, details: Details) -> None:
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(L, L, L, L)
        layout.setSpacing(L)
        heading = QLabel(details.title, wordWrap=True)
        heading.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(mark(heading, role="heading"))
        layout.addWidget(_form(details.rows))
        if details.target:
            button = QPushButton("Open that map")
            button.setToolTip("You can also double-click the door on the map")
            button.clicked.connect(lambda: self.follow.emit(*details.target))
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        if details.technical:
            self._add_technical(layout, details)
        layout.addStretch(1)
        self.setWidget(body)

    def _add_technical(self, layout: QVBoxLayout, details: Details) -> None:
        toggle = QToolButton(text="Technical details", checkable=True, autoRaise=True)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        form = _form(details.technical, dim=True)

        def switch(on: bool) -> None:
            self._technical_open = on
            form.setVisible(on)
            toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)

        toggle.toggled.connect(switch)
        toggle.setChecked(self._technical_open)
        switch(self._technical_open)
        layout.addWidget(toggle, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(form)


def _form(rows: tuple[tuple[str, str], ...], dim: bool = False) -> QWidget:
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


class TopPanel(QStackedWidget):
    """The tile palette, object list or script list, depending on the mode."""

    def __init__(self) -> None:
        super().__init__()
        self.palette_view = TilePalette()
        holder = QScrollArea()
        holder.setWidgetResizable(True)
        holder.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        layout = set_margins(QVBoxLayout(inner), 0, M)
        layout.addWidget(self.palette_view)
        layout.addStretch(1)
        holder.setWidget(inner)
        self.objects = ObjectList()
        self.scripts = ScriptList()
        for widget in (holder, self.objects, self.scripts):
            self.addWidget(widget)
