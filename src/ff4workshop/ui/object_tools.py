"""Placing, moving, copying and deleting things on the map with the mouse and keys."""

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

from ff4workshop.model.data_refs import DataRef
from ff4workshop.model.maps import (
    Chest,
    Door,
    EventTrigger,
    Facing,
    GameMap,
    MapObject,
    Npc,
)
from ff4workshop.model.texts import TextRef
from ff4workshop.services.details import title_of
from ff4workshop.services.object_editing import NAMES, ObjectEditor
from ff4workshop.services.object_groups import count_of
from ff4workshop.services.object_tiles import Cells, ObjectTiles
from ff4workshop.services.painting import LAYER1
from ff4workshop.ui.door_dialog import DoorDialog
from ff4workshop.ui.object_drag import ObjectDrag
from ff4workshop.ui.object_group import ObjectGroup
from ff4workshop.ui.shared_question import EVERYWHERE, SEPARATE, ask_shared_characters

if TYPE_CHECKING:
    from ff4workshop.ui.map_view import MapView

KINDS = (Chest, Door, EventTrigger, Npc)
Work = Callable[[], MapObject | None]


class ObjectTools(QObject, ObjectGroup):
    changed = Signal()
    """What can be done now is different: something was selected, copied or put away."""
    hint = Signal(str)

    def __init__(self, view: "MapView") -> None:
        QObject.__init__(self, view)
        ObjectGroup.__init__(self)
        self._view = view
        self.editor: ObjectEditor | None = None
        self.tiles: ObjectTiles | None = None
        self.placing: type[MapObject] | None = None
        """What the next click on the map adds."""
        self.clipboard: tuple[tuple[MapObject, ...], int] | None = None
        """Copied things, and the map they are from."""
        self._drag = ObjectDrag(view)
        self._again = False
        self._agreed: set[int] = set()
        """Shared character lists that the user wants to change everywhere."""

    def load(self, editor: ObjectEditor) -> None:
        self.editor, self.tiles = editor, ObjectTiles(editor.maps)
        self.clipboard = None
        self._agreed.clear()
        self._drag.drop()
        self.cancel()

    # State

    @property
    def number(self) -> int:
        return self._view.scene.map.number

    @property
    def selected(self) -> MapObject | None:
        return self._view.canvas.selected_object

    @property
    def usable(self) -> bool:
        """Whether there is a map to put things on."""
        return bool(self._view.scene and self._view.scene.map.layer1)

    def why_not(self, kind: type[MapObject]) -> str:
        """Why something cannot be added to this map, or nothing."""
        if not self.usable:
            return "This map has no layout"
        if self._view.scene.map.world is not None and kind in (Chest, Npc):
            return f"The game cannot have a {NAMES[kind]} on a world map"
        return ""

    def arm(self, kind: type[MapObject] | None) -> None:
        """Make the next click on the map add something."""
        self.placing = kind
        cross = Qt.CursorShape.CrossCursor
        viewport = self._view.canvas.viewport()
        if kind is None:
            viewport.unsetCursor()
            self.hint.emit("")
        else:
            viewport.setCursor(cross)
            self.hint.emit(
                f"Click where the {NAMES[kind]} should go. Hold Shift to add several. Esc cancels."
            )
        self.changed.emit()

    def cancel(self) -> None:
        self.put_back()
        self.arm(None)

    # Mouse

    def press(self, x: int, y: int) -> None:
        keys = QApplication.keyboardModifiers()
        if self.placing:
            kind, more = self.placing, keys & Qt.KeyboardModifier.ShiftModifier
            self.arm(None)
            self.add(kind, x, y)
            if more:
                self.arm(kind)
            return
        if self._press_group(x, y, keys):
            return
        found = self._view.objects_at(x, y)
        self._again = self.selected in found
        if not self._again:
            # Scrolling now would move the map under the mouse.
            self._view.show_object(found[0] if found else None, scroll=False)
        item = self.selected
        self._drag.start([item] if item else [], x, y)

    def drag(self, x: int, y: int) -> None:
        if self._box:
            self._drag_box(x, y)
        elif self._drag.items:
            self._drag.move(self.tiles, *self._view.scene.map.grid.nearest(x, y))

    def release(self) -> None:
        self._end_box()
        if not self._drag.items:
            return
        if len(self._drag.items) > 1:
            self._release_group()
            return
        held, offset = self._drag.items[0], self._drag.offset
        if offset and offset != (0, 0):
            self._move(self._drag.map, held, held.x + offset[0], held.y + offset[1])
        elif offset is None and self._again:
            # Clicking again moves on to the next thing in the same place.
            found = self._view.objects_at(held.x, held.y)
            if held in found:
                following = found[(found.index(held) + 1) % len(found)]
                self._view.show_object(following, scroll=False)
        self.put_back()

    def put_back(self) -> None:
        """Stop dragging without moving anything."""
        self._end_box()
        self._drag.put_back()

    def drop(self) -> MapObject | None:
        """Stop dragging, because the map is drawn again. Return what was held."""
        return self._drag.drop()

    # Editing

    def add(self, kind: type[MapObject], x: int, y: int) -> None:
        if not self.usable:
            return
        cells = self.tiles.placing(self._view.scene.map, kind, x, y)
        if kind is Door:
            self._add_door(x, y, cells)
            return
        self._do(
            f"Add {NAMES[kind]}", lambda: self.editor.add(self.number, kind, x, y),
            cells, people=kind is Npc,
        )  # fmt: skip

    def move(self, x: int, y: int) -> None:
        item = self.selected
        if (item.x, item.y) != (x, y):
            self._move(self._view.scene.map, item, x, y)

    def _move(self, game_map: GameMap, item: MapObject, x: int, y: int) -> None:
        cells, followed = self.tiles.moving(game_map, item, x, y), []
        self._do(
            f"Move {NAMES[type(item)]}",
            lambda: followed.extend(self.editor.move(self.number, item, x, y)),
            cells, people=isinstance(item, Npc),
        )  # fmt: skip
        if followed:
            names = ", ".join(map(self.editor.maps.name, followed))
            self.hint.emit(f"The way out moved along: {names}")

    def change(self, record: bytes) -> None:
        """Give the selected thing other bytes."""
        item = self.selected
        if item and record != item.raw:
            self._do(
                f"Change {NAMES[type(item)]}",
                lambda: self.editor.change(self.number, item, record),
                people=isinstance(item, Npc),
            )

    def run(self, name: str, work: Callable[[], object], *, people: bool = False) -> None:
        """Do something else to the selected thing."""
        self._do(name, lambda: work() and None, people=people)

    def edit_text(self, ref: TextRef) -> None:
        self._view.text_wanted.emit(ref)

    def open_data(self, ref: DataRef) -> None:
        self._view.data_wanted.emit(ref)

    def delete(self) -> None:
        self.put_back()
        if len(self.chosen) > 1:
            self._delete_all(self.chosen)
            return
        item = self.selected
        if item is None or not self._may_delete(item):
            return
        cells = self.tiles.removing(self._view.scene.map, item)
        self._do(
            f"Delete {NAMES[type(item)]}", lambda: self.editor.delete(self.number, item),
            cells, people=isinstance(item, Npc), keep=False,
        )  # fmt: skip

    def copy(self) -> None:
        self.put_back()
        if self.chosen:
            self.clipboard = (tuple(self.chosen), self.number)
            self.hint.emit("Click a tile, then paste")
            self.changed.emit()

    def paste(self) -> None:
        self.put_back()
        if not self.clipboard or not self.usable:
            return
        if self._view.last_cell is None:
            self.hint.emit("Click the tile to paste to first")
            return
        (items, source), (x, y) = self.clipboard, self._view.last_cell
        if len(items) > 1:
            self._paste_all(items, source, x, y)
            return
        item = items[0]
        game_map, before = self._view.scene.map, self.selected
        cells = self.tiles.placing(game_map, type(item), x, y)
        self._do(
            f"Paste {NAMES[type(item)]}",
            lambda: self.editor.paste(self.number, item, source, x, y),
            cells, people=isinstance(item, Npc) and game_map.world is None,
        )  # fmt: skip
        if isinstance(item, Chest):
            self._tell_guard(item, before)

    def _tell_guard(self, copied: Chest, before: MapObject | None) -> None:
        """Chests have the number of a guard, which is another battle on the other side."""
        chest = self.selected
        if chest == before or not isinstance(chest, Chest) or chest.battle == copied.battle:
            return
        labels = self.editor.maps.labels
        self.hint.emit(
            f"On this map the chest is guarded by {labels.battle(chest.battle)}, "
            f"not by {labels.battle(copied.battle)}. You can choose another guard"
        )

    def chest_picture(self, chest: Chest) -> tuple[bool, bool]:
        """Whether a chest has a chest tile, and whether the tileset has one."""
        return self.tiles.shows_chest(self._view.scene.map, chest)

    def can_fix_tile(self) -> bool:
        """Whether another tile would make the selected thing work."""
        item, game_map = self.selected, self._view.scene.map
        if item is None or isinstance(item, Npc) or not game_map.grid.contains(item.x, item.y):
            return False
        runs = self.tiles.runs(game_map, item.x, item.y)
        return not runs and bool(self.tiles.fixing(game_map, item.x, item.y))

    def fix_tile(self) -> None:
        """Change the tile under the selected thing to one that runs it."""
        item = self.selected
        cells = self.tiles.fixing(self._view.scene.map, item.x, item.y)
        self._do("Change the tile", lambda: None, cells)

    def choose_door(self) -> None:
        """Pick where the selected door leads, on that map."""
        door = self.selected
        dialog = DoorDialog(self._view, self.editor, self.tiles, self.number, door)
        if dialog.exec() == DoorDialog.DialogCode.Accepted:
            self._do("Change where a door leads", lambda: dialog.apply(door))
        dialog.deleteLater()

    def _add_door(self, x: int, y: int, cells: Cells) -> None:
        """Ask where a new door leads before making it."""
        target, (to_x, to_y) = self.editor.start_of_door(self.number, x, y)
        new = Door(0, x, y, target, None, to_x, to_y, Facing.DOWN)
        dialog = DoorDialog(self._view, self.editor, self.tiles, self.number, new)
        if dialog.exec() == DoorDialog.DialogCode.Accepted:
            self._do(
                "Add door", lambda: dialog.apply(self.editor.add(self.number, Door, x, y)), cells
            )
        dialog.deleteLater()

    def _do(
        self, name: str, work: Work, cells: Cells | None = None,
        *, people: bool = False, keep: bool = True,
    ) -> None:  # fmt: skip
        """Make one undo step of an edit and the tiles that go with it, then select it."""
        dragged = self._drag.items[0] if self._drag.items else None
        item, number, made = dragged or self.selected, self.number, []
        separate = False
        if people:
            answer = self._ask_about_list()
            if answer is None:
                self.put_back()
                self._view.show_object(item)
                return
            separate = answer == SEPARATE
        if cells and not self._view.may_paint(LAYER1)[0]:
            self.put_back()
            self._view.show_object(item)
            return

        def edit() -> None:
            with self.editor.session.step(name, number):
                if separate:
                    self.editor.separate_list(number)
                made.append(work())
                if cells:
                    self._view.editor.set_cells(number, LAYER1, cells)

        if self._view.edit(edit):
            chosen = made[0] or (self.editor.find(number, item) if item and keep else None)
            self._view.show_object(chosen, scroll=not dragged)

    def _ask_about_list(self) -> str | None:
        """What to do about other maps with the same characters. None stops the edit."""
        users = self.editor.list_users(self.number)
        index = self.editor.maps.npc_list(self.number)
        if len(users) == 1 or index in self._agreed:
            return EVERYWHERE
        answer = ask_shared_characters(self._view, self.editor.maps, users)
        if answer == EVERYWHERE:
            self._agreed.add(index)
        return answer

    def _may_delete(self, item: MapObject) -> bool:
        if not isinstance(item, Npc) or not self.editor.moved_by_events(self.number, item):
            return True
        box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", "", parent=self._view)
        box.setText("Events on this map move its characters.")
        box.setInformativeText(
            "They find them by their place in the list. Without this one, they will move the "
            "wrong ones. To keep the events working, move it out of sight instead."
        )
        delete = box.addButton("Delete anyway", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        return box.clickedButton() is delete

    # The right-click menu

    def _name_of(self, items: Sequence[MapObject]) -> str:
        return count_of(items) if len(items) > 1 else title_of(self.editor.maps, items[0])

    def fill_menu(self, menu: QMenu, x: int, y: int) -> None:
        if self.chosen:
            name = self._name_of(self.chosen)
            menu.addAction(f"Copy {name}").triggered.connect(self.copy)
            menu.addAction(f"Delete {name}").triggered.connect(self.delete)
        if self.clipboard:
            name = self._name_of(self.clipboard[0])
            menu.addAction(f"Paste {name} here").triggered.connect(self.paste)
        menu.addSeparator()
        menu.setToolTipsVisible(True)
        for kind in KINDS:
            action = menu.addAction(f"Add {NAMES[kind]} here")
            action.triggered.connect(lambda _=False, kind=kind: self.add(kind, x, y))
            action.setEnabled(not self.why_not(kind))
            action.setToolTip(self.why_not(kind))
        menu.addSeparator()
