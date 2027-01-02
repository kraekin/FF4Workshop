"""The map view: zooming, scrolling, selecting and overlays."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QFrame, QWidget

from ff4workshop.model.maps import Grid, MapObject, Npc
from ff4workshop.services.painting import LAYER1
from ff4workshop.services.paths import Walk
from ff4workshop.services.scene import Scene
from ff4workshop.services.world_rules import Vehicle
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui import canvas_marks as marks
from ff4workshop.ui.kit import COLORS
from ff4workshop.ui.map_area import MapArea
from ff4workshop.ui.map_picture import MapPicture, walking_image
from ff4workshop.ui.world_picture import WorldPicture
from ff4workshop.ui.zoom_area import Area

_TICK_MS = 66
_TICK_TIME = 4
_ARROWS = {
    Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1),
}  # fmt: skip
_FOR_MENU = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
_SIDES = {Qt.MouseButton.BackButton: -1, Qt.MouseButton.ForwardButton: 1}


class MapCanvas(MapArea):
    hovered = Signal(int, int)
    """The tile under the mouse, or -1, -1."""
    clicked = Signal(int, int)
    dragged = Signal(int, int)
    """The mouse moved to another tile with the left button down. It may be off the map."""
    released = Signal()
    clicked_outside = Signal()
    """A click next to the map, where there are no tiles."""
    double_clicked = Signal(int, int)
    menu_wanted = Signal(int, int, QPoint)
    """A right click on a tile, and where on the screen it was."""
    side_button = Signal(int)
    """The button on the side of the mouse that goes back (-1) or forward (1)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumSize(320, 240)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.picture: MapPicture | WorldPicture | None = None
        self.message = ""
        self._options: dict[str, bool] = {}
        """Which parts of the picture are shown. A new picture gets the same ones."""
        self.show_markers = False
        self.show_grid = False
        self.selected_object: MapObject | None = None
        self.selected_group: tuple[MapObject, ...] = ()
        """Several things that are selected at once. Then there is no selected object."""
        self.selected_cell: tuple[int, int] | None = None
        self._selection: Area | None = None
        self._problems: list[tuple[int, int]] = []
        self._labels: list[tuple[int, int, str]] = []
        self._areas: list[Area] = []
        self._chosen_area: Area | None = None
        self._places: list[Area] = []
        self._walks: list[Walk] = []
        self._brush: QImage | None = None
        self._brush_size = (1, 1)
        self._show_brush = self._whole_brush = False
        self._hover: tuple[int, int] | None = None
        self._pressed: tuple[int, int] | None = None
        self._walking: QImage | None = None
        self.arrow: Callable[[int, int], bool] | None = None
        """Does something with an arrow key. If it returns False, the key scrolls."""
        self.take: Callable[[int, int], bool] | None = None
        """Does something with a right click. If it returns False, the menu opens. The menu also
        opens with Ctrl or Shift, and with the menu key."""
        self._show_walking = False
        self.vehicle = Vehicle.FOOT
        """Whose way the walking colours show on a world map."""
        self._timer = QTimer(self, interval=_TICK_MS)
        self._timer.timeout.connect(self._tick)

    # Content

    def set_scene(self, scene: Scene | WorldScene | None, message: str = "") -> None:
        self.message = message
        self.picture = None
        if scene:
            world = scene.map.world is not None
            self.picture = WorldPicture(scene) if world else MapPicture(scene)
            self.use_zooms(world)
            for name, on in self._options.items():
                setattr(self.picture, name, on)
        self.selected_object = self.selected_cell = None
        self.selected_group = ()
        self._walking = None
        self._areas, self._chosen_area, self._places, self._walks = [], None, [], []
        if self.fitting:
            self._fit_now()
        self.refresh()
        self.update_scrollbars()

    def refresh(self) -> None:
        if self.picture:
            self.picture.draw()
        self.viewport().update()

    def paint(self, layer: int, cells: dict[int, int]) -> None:
        """Change tiles in the picture. The project is changed separately."""
        area = self.picture.paint(layer, cells)
        self._walking = None
        zoom, origin = self.zoom, self.origin()
        view = QRect(area.topLeft() * zoom + origin, area.size() * zoom)
        self.viewport().update(self.viewport().rect() if self._show_walking else view)

    def set_selection(self, area: Area | None, *, keep: bool = False) -> None:
        """Outline an area. keep leaves the outline of a tile, for later."""
        self._selection = area
        if not keep:
            self.selected_cell = None
        self.viewport().update()

    def set_brush(
        self, image: QImage | None, shown: bool, size: tuple[int, int] = (1, 1),
        *, whole: bool = False,
    ) -> None:  # fmt: skip
        """Show what a click would paint, or only the tiles it would change.

        One that stays whole does not go past the edge of the map.
        """
        self._brush, self._show_brush, self._brush_size = image, shown, size
        self._whole_brush = whole
        self.viewport().update()

    def show_objects(self) -> None:
        """Draw the things on the map again, after they have changed in the scene."""
        self.selected_object = self.selected_cell = None
        self.selected_group = ()
        self.picture.chosen_npc = None
        self.refresh()

    def show_moved(
        self, items: list[MapObject], objects: tuple[MapObject, ...], cells: dict[int, int]
    ) -> None:
        """Draw things in another place, and the layer 1 tiles that change with them."""
        scene = self.picture.scene
        scene.show_objects(replace(scene.map, objects=objects))
        if cells:
            self.paint(LAYER1, cells)
        if any(isinstance(item, Npc) for item in items):
            self.refresh()
        if len(items) > 1:
            self.select_group(items)
        else:
            self.select_object(items[0])

    def set_problems(self, cells: list[tuple[int, int]]) -> None:
        if cells != self._problems:
            self._problems = cells
            self.viewport().update()

    def set_labels(self, places: list[tuple[int, int, str]]) -> None:
        """Mark tiles with a name: x, y, name."""
        self._labels = places
        self.viewport().update()

    def set_walks(self, walks: list[Walk]) -> None:
        """Draw where people go in an event."""
        if walks != self._walks:
            self._walks = walks
            self.viewport().update()

    def _paint_walks(self, painter: QPainter) -> None:
        for walk in self._walks:
            for tiles, strong in ((walk.before, False), (walk.now, True)):
                points = [self.cell_rect(*tile).center() for tile in tiles]
                if len(points) > 1:
                    marks.paint_path(painter, points, strong)
            marks.paint_stop(painter, self.cell_rect(*walk.now[0]))

    def set_areas(self, areas: list[Area], chosen: Area | None = None) -> None:
        """Divide the map into areas, one of which can be chosen."""
        self._areas, self._chosen_area = areas, chosen
        self.viewport().update()

    def set_places(self, places: list[Area]) -> None:
        """Mark places that the game treats in a special way."""
        self._places = places
        self.viewport().update()

    def set_vehicle(self, vehicle: Vehicle) -> None:
        self.vehicle, self._walking = vehicle, None
        self.viewport().update()

    def set_option(self, name: str, on: bool) -> None:
        self._options[name] = on
        if self.picture:
            setattr(self.picture, name, on)
            self.refresh()

    def set_markers(self, on: bool) -> None:
        self.show_markers = on
        self.viewport().update()

    def set_grid(self, on: bool) -> None:
        self.show_grid = on
        self.viewport().update()

    def set_walking(self, on: bool) -> None:
        self._show_walking = on
        self.viewport().update()

    def set_animated(self, on: bool) -> None:
        if on:
            self._timer.start()
        else:
            self._timer.stop()

    def select_object(self, item: MapObject | None) -> None:
        self.selected_object, self.selected_group = item, ()
        self.selected_cell = (item.x, item.y) if item else None
        if self.picture:
            chosen = item.index if isinstance(item, Npc) else None
            if chosen != self.picture.chosen_npc:
                self.picture.chosen_npc = chosen
                self.refresh()
        self.viewport().update()

    def select_group(self, items: list[MapObject]) -> None:
        self.select_object(None)
        self.selected_group = tuple(items)

    def select_cell(self, x: int, y: int) -> None:
        self.select_object(None)
        self.selected_cell = (x, y)

    def _tick(self) -> None:
        # Zoomed out, the movement is too small to see.
        if self.picture and self.isVisible() and self.zoom >= 1:
            scene = self.picture.scene
            if scene.advance(scene.time + _TICK_TIME):
                self.refresh()

    def map_size(self) -> QSize:
        return self.picture.size * self.zoom if self.picture else QSize(0, 0)

    def grid(self) -> Grid | None:
        return self.picture.scene.map.grid if self.picture else None

    def centre_cell(self) -> tuple[int, int]:
        """The tile in the middle of the window."""
        return self.picture.scene.map.grid.nearest(*self.cell_near(self.viewport().rect().center()))

    # Mouse

    def cell_at(self, point: QPoint) -> tuple[int, int] | None:
        cell = self.cell_near(point)
        return cell if self.picture and self.picture.scene.map.grid.contains(*cell) else None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        if event.button() == Qt.MouseButton.MiddleButton:
            self.take_hold(point)
        elif event.button() == Qt.MouseButton.LeftButton:
            if cell := self.cell_at(point):
                self._pressed = cell
                self.clicked.emit(*cell)
            else:
                self.clicked_outside.emit()
        elif event.button() in _SIDES:
            self.side_button.emit(_SIDES[event.button()])

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        self.pull(point)
        cell = self.cell_at(point)
        if self._pressed and event.buttons() & Qt.MouseButton.LeftButton:
            self.follow_drag(point)
            self.dragged_to(point)
        self._set_hover(cell)
        self.hovered.emit(*(cell or (-1, -1)))

    def dragged_to(self, point: QPoint) -> None:
        near = self.cell_near(point)
        if self._pressed and near != self._pressed:
            self._pressed = near
            self.dragged.emit(*near)

    @property
    def hovered_cell(self) -> tuple[int, int] | None:
        """The tile under the mouse."""
        return self._hover

    def _brush_area(self) -> Area:
        (x, y), (width, height) = self._hover, self._brush_size
        if self._whole_brush:
            grid = self.grid()
            x, y = max(min(x, grid.width - width), 0), max(min(y, grid.height - height), 0)
        return x, y, width, height

    def _set_hover(self, cell: tuple[int, int] | None) -> None:
        if cell != self._hover:
            self._hover = cell
            if self._show_brush:
                self.viewport().update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.MiddleButton:
            self.let_go()
            self.viewport().unsetCursor()
        elif event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = None
            self.end_drag()
            self.released.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        cell = self.cell_at(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and cell:
            # Quick single clicks while painting arrive here too.
            self._pressed = cell
            self.double_clicked.emit(*cell)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        if cell := self.cell_at(event.pos()):
            # The menu takes the release of the left button, if it is still down.
            self._pressed = None
            self.end_drag()
            plain = event.reason() is QContextMenuEvent.Reason.Mouse and not (
                event.modifiers() & _FOR_MENU
            )
            if not (plain and self.take and self.take(*cell)):
                self.menu_wanted.emit(*cell, event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        way = _ARROWS.get(event.key())
        plain = not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if not (way and plain and self.arrow and self.arrow(*way)):
            super().keyPressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(None)
        self.hovered.emit(-1, -1)

    # Painting

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), QColor("#101113"))
        if self.picture is None:
            painter.setPen(QColor(COLORS["text_dim"]))
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            area = self.viewport().rect().adjusted(24, 24, -24, -24)
            painter.drawText(area, flags, self.message)
            return
        target = QRect(self.origin(), self.map_size())
        self.picture.render(painter, target.topLeft(), self.zoom, event.rect())
        if self._show_walking:
            if self._walking is None:
                world = self.picture.scene.map.world is not None
                vehicle = self.vehicle if world else Vehicle.FOOT
                self._walking = walking_image(self.picture.scene, vehicle)
            painter.drawImage(target, self._walking)
        if self.show_grid and self.zoom > 1:
            marks.paint_grid(painter, target, self.cell_size, event.rect())
        if self._areas:
            chosen = self._chosen_area and self.area_rect(self._chosen_area)
            marks.paint_areas(painter, map(self.area_rect, self._areas), chosen)
        if self._places:
            marks.paint_places(painter, [self.area_rect(area) for area in self._places])
        if self.show_markers:
            for item in self.picture.scene.map.objects:
                marks.paint_marker(painter, item, self.cell_rect(item.x, item.y), self.zoom)
        for cell in self._problems:
            marks.paint_problem(painter, self.cell_rect(*cell))
        top = min((y for _, y, _ in self._labels), default=0)
        for place, (x, y, name) in enumerate(self._labels):
            # Two places next to each other need their names on different sides.
            above = y == top and not any(o[1] == top for o in self._labels[:place])
            marks.paint_label(painter, self.cell_rect(x, y), name, above)
        if self._show_brush and self._hover and not self._pressed:
            marks.paint_brush(painter, self.area_rect(self._brush_area()), self._brush)
        if self._selection:
            marks.outline(painter, self.area_rect(self._selection))
        elif self.selected_cell:
            marks.outline(painter, self.cell_rect(*self.selected_cell))
        for item in self.selected_group:
            marks.outline(painter, self.cell_rect(item.x, item.y))
        self._paint_walks(painter)
