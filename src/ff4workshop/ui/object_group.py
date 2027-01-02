"""Choosing several things on the map at once, and moving, copying and deleting them together."""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import count

from PySide6.QtCore import Qt

from ff4workshop.model.maps import GameMap, MapObject, Npc
from ff4workshop.services import painting
from ff4workshop.services.object_groups import count_of, in_order, inside, kept_on_map, moved
from ff4workshop.services.painting import LAYER1
from ff4workshop.ui.shared_question import SEPARATE


@dataclass
class Nudged:
    """Things that the arrow keys moved. The next key begins again from the first place."""

    items: tuple[MapObject, ...]
    map: GameMap
    offset: tuple[int, int]
    separate: bool
    step: object
    """Marks the undo step."""
    now: list[MapObject]


class ObjectGroup:
    """A part of ObjectTools. It uses its view, editor, tiles and questions."""

    def __init__(self) -> None:
        self._box: tuple[int, int] | None = None
        """Where the mouse began to drag around things."""
        self._kept: list[MapObject] = []
        self._pressed_on: MapObject | None = None
        self._nudged: Nudged | None = None
        self._nudges = count()

    @property
    def chosen(self) -> list[MapObject]:
        """Everything that is selected."""
        group = self._view.canvas.selected_group
        return list(group) if group else [self.selected] if self.selected else []

    def choose(self, items: Sequence[MapObject]) -> None:
        """Select these, which can be nothing, one thing or several."""
        items = list(dict.fromkeys(items))
        if len(items) > 1:
            self._view.show_group(items)
        elif items != self.chosen or self._view.canvas.selected_group:
            self._view.show_object(items[0] if items else None, scroll=False)

    def choose_all(self) -> None:
        if self.usable:
            self.put_back()
            self.choose(self._view.scene.map.objects)

    # Mouse

    def _press_group(self, x: int, y: int, keys: Qt.KeyboardModifier) -> bool:
        """Begin what has to do with several things. False if it is about one."""
        found, chosen = self._view.objects_at(x, y), self.chosen
        here = next((item for item in chosen if item in found), None)
        if keys & Qt.KeyboardModifier.ControlModifier and found:
            left = [item for item in chosen if item != here]
            self.choose(left if here else [*chosen, found[0]])
            return True
        if here and len(chosen) > 1:
            self._pressed_on = here
            self._drag.start(chosen, x, y)
            return True
        if found:
            return False
        adding = keys & Qt.KeyboardModifier.ControlModifier
        self._kept = chosen if adding else []
        if not adding:
            self._view.show_object(None, scroll=False)
        self._box = (x, y)
        return True

    def _drag_box(self, x: int, y: int) -> None:
        game_map = self._view.scene.map
        area = painting.between(self._box, (x, y), game_map.grid)
        self.choose([*self._kept, *inside(game_map, area)])
        self._view.canvas.set_selection(area, keep=True)

    def _end_box(self) -> None:
        if self._box:
            self._box = None
            self._view.canvas.set_selection(None, keep=True)

    def _release_group(self) -> None:
        items, offset = self._drag.items, self._drag.offset
        game_map, pressed = self._drag.map, self._pressed_on
        self.put_back()
        if offset and offset != (0, 0):
            self._move_all(items, game_map, offset)
        elif offset is None:
            self._view.show_object(pressed, scroll=False)

    # Moving

    def _move_all(
        self, items: Sequence[MapObject], game_map: GameMap, offset: tuple[int, int],
        again: Nudged | None = None, step: object = None,
    ) -> Nudged | None:  # fmt: skip
        """Move things as one undo step. With again, take its step back first."""
        _, cells, _ = moved(self.tiles, game_map, items, *offset)
        separate, people = bool(again and again.separate), any(_is_npc(item) for item in items)
        if people and not again:
            answer = self._ask_about_list()
            if answer is None:
                return None
            separate = answer == SEPARATE
        if cells and not self._view.may_paint(LAYER1)[0]:
            return None
        number, name = self.number, f"Move {count_of(items)}"

        def edit() -> None:
            session = self.editor.session
            if again:
                session.undo()
            if offset == (0, 0):
                return
            with session.step(name, number, step):
                if separate:
                    self.editor.separate_list(number)
                for item in in_order(items, *offset):
                    self.editor.move(number, item, item.x + offset[0], item.y + offset[1])
                if cells:
                    self._view.editor.set_cells(number, LAYER1, cells)

        if not self._view.edit(edit):
            return None
        now = [self.editor.find(number, item) for item in items]
        self.choose(now)
        return Nudged(tuple(items), game_map, offset, separate, step, now)

    def nudge(self, across: int, down: int) -> bool:
        """Move what is chosen by one tile. False if that is nothing."""
        items = self.chosen
        if not items or not self.usable:
            return False
        if self._drag.items or self._box:
            return True
        known = self._nudged
        if known and known.now == items and self.editor.session.last_mark == known.step:
            offset = known.offset[0] + across, known.offset[1] + down
            items, game_map, step = known.items, known.map, known.step
        else:
            known, offset, step = None, (across, down), ("nudge", next(self._nudges))
            game_map = self._view.scene.map
        offset = kept_on_map(game_map, items, *offset)
        if offset != (known.offset if known else (0, 0)):
            self._nudged = self._move_all(items, game_map, offset, known, step)
        return True

    # Deleting and copying

    def _delete_all(self, items: list[MapObject]) -> None:
        people = [item for item in items if _is_npc(item)]
        if people and not self._may_delete(min(people, key=lambda npc: npc.index)):
            return

        def work() -> None:
            for item in sorted(items, key=lambda item: -item.index):
                here = self.editor.maps.get(self.number)
                cells = self.tiles.removing(here, item)
                self.editor.delete(self.number, item)
                if cells:
                    self._view.editor.set_cells(self.number, LAYER1, cells)

        self._do_all(f"Delete {count_of(items)}", items, work)

    def _paste_all(self, items: Sequence[MapObject], source: int, x: int, y: int) -> None:
        """Put copies on the map, with the corner of them all at a tile."""
        left, top = min(item.x for item in items), min(item.y for item in items)
        game_map = self._view.scene.map
        across, down = kept_on_map(game_map, items, x - left, y - top)

        def work() -> None:
            for item in items:
                to_x, to_y = item.x + across, item.y + down
                here = self.editor.maps.get(self.number)
                cells = self.tiles.placing(here, type(item), to_x, to_y)
                self.editor.paste(self.number, item, source, to_x, to_y)
                if cells:
                    self._view.editor.set_cells(self.number, LAYER1, cells)

        if self._do_all(f"Paste {count_of(items)}", items, work):
            # New ones are the last of their kind.
            wanted = Counter(map(type, items))
            now = self._view.scene.map.objects
            self.choose([
                item for kind, number in wanted.items()
                for item in [other for other in now if type(other) is kind][-number:]
            ])  # fmt: skip

    def _do_all(self, name: str, items: Sequence[MapObject], work: Callable[[], None]) -> bool:
        """Make one undo step of an edit to several things and their tiles."""
        separate = False
        if any(map(_is_npc, items)) and self._view.scene.map.world is None:
            answer = self._ask_about_list()
            if answer is None:
                return False
            separate = answer == SEPARATE
        if not all(map(_is_npc, items)) and not self._view.may_paint(LAYER1)[0]:
            return False

        def edit() -> None:
            with self.editor.session.step(name, self.number):
                if separate:
                    self.editor.separate_list(self.number)
                work()

        return self._view.edit(edit)


def _is_npc(item: MapObject) -> bool:
    return isinstance(item, Npc)
