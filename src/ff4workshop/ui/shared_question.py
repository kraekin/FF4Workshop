"""Asking what to do before painting on something that other maps use too."""

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QMessageBox, QWidget

from ff4workshop.model.maps import GameMap
from ff4workshop.services.map_editing import LAYER_NAMES, MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.painting import LAYER2
from ff4workshop.ui.kit import L

if TYPE_CHECKING:
    from ff4workshop.ui.map_view import MapView

SEPARATE, EXPAND, EVERYWHERE = "separate", "expand", "everywhere"


class SharedLayouts:
    """Remembers which shared layouts the user wants to change everywhere."""

    def __init__(self, view: "MapView") -> None:
        self._view = view
        self._agreed: set[tuple[str, int]] = set()

    def forget(self) -> None:
        self._agreed.clear()

    def may_paint(self, layer: int) -> tuple[bool, bool]:
        """Whether painting on a layer may go on, and whether the user had to be asked."""
        view, editor, game_map = self._view, self._view.editor, self._view.scene.map
        number = game_map.number
        if layer == LAYER2 and game_map.layer2 is None:
            question = f"This map has no {LAYER_NAMES[layer]}. Add one?"
            answer = QMessageBox.question(view, "FF4Workshop", question)
            yes = answer == QMessageBox.StandardButton.Yes
            return yes and view.edit(lambda: editor.add_layer2(number)), True
        layout = editor.layout_of(number, layer)
        if layout in self._agreed or len(editor.uses(number, layer)) == 1:
            return True, False
        free = editor.copy_room(number, layer)
        answer = ask_shared(view, view.maps, editor, game_map, layer, free)
        if answer == EVERYWHERE:
            self._agreed.add(layout)
            return True, True
        if answer in (SEPARATE, EXPAND):
            expand = answer == EXPAND
            return view.edit(lambda: editor.separate(number, layer, expand=expand)), True
        return False, True


def ask_shared(
    parent: QWidget, maps: Maps, editor: MapEditor, game_map: GameMap, layer: int, free: int
) -> str | None:
    """Return what to do, or None to leave everything as it is.

    EXPAND means to expand the ROM first, and then make the separate copy.
    """
    uses = editor.uses(game_map.number, layer)
    name, cost = LAYER_NAMES[layer], editor.separate_cost(game_map.number, layer)
    box = QMessageBox(parent)
    box.setWindowTitle("FF4Workshop")
    box.setIcon(QMessageBox.Icon.Question)
    box.setText(f"This {name} is shared. It is used in {len(uses)} places.")
    text = f"A separate copy for this map takes {cost:,} bytes. {max(free, 0):,} are free."
    expand = cost > free and not maps.session.expanded
    if expand:
        text += (
            "\n\nThat is too much for the original ROM size. Expanding the ROM to 2 MB makes "
            "room, and the game plays the same."
        )
    elif cost > free:
        text += "\n\nThat is too much. Another map has to get smaller before you can export."
    box.setInformativeText(text)
    box.setDetailedText(
        "\n".join(f"{maps.name(use.map)} (map {use.map}), {LAYER_NAMES[use.layer]}" for use in uses)
    )
    roles = QMessageBox.ButtonRole
    separate = box.addButton(
        "Expand and make a copy" if expand else "Make a separate copy", roles.AcceptRole
    )
    everywhere = box.addButton(f"Change all {len(uses)}", roles.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(separate)
    # The default button has bolder text, which the box does not plan for.
    separate.setMinimumWidth(separate.sizeHint().width() + 2 * L)
    box.exec()
    return {separate: EXPAND if expand else SEPARATE, everywhere: EVERYWHERE}.get(
        box.clickedButton()
    )


def ask_other_tiles(parent: QWidget, maps: Maps, game_map: GameMap) -> str | None:
    """Ask before tiles of another tileset go on a map. Return EVERYWHERE to paste them anyway,
    or SEPARATE to build a tileset with them instead."""
    box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", "", parent=parent)
    box.setText("The copied tiles are from another tileset.")
    box.setInformativeText(
        f"This map has the tileset {maps.tileset_name(game_map.graphics)}, so other tiles will "
        "show in their places."
        + ("" if game_map.world is not None
           else " To use tiles of both here, build a tileset of your own.")
    )  # fmt: skip
    roles = QMessageBox.ButtonRole
    paste = box.addButton("Paste anyway", roles.AcceptRole)
    build = None
    if game_map.world is None:
        build = box.addButton("Build a tileset...", roles.ActionRole)
    cancel = box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(cancel)
    cancel.setMinimumWidth(cancel.sizeHint().width() + 2 * L)
    box.exec()
    clicked = box.clickedButton()
    return EVERYWHERE if clicked is paste else SEPARATE if build and clicked is build else None


def ask_shared_characters(parent: QWidget, maps: Maps, users: list[int]) -> str | None:
    """Ask before changing a list of characters that several maps show."""
    box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", "", parent=parent)
    box.setText(f"These characters are on {len(users)} maps at once.")
    box.setInformativeText(
        "The maps share one list of who stands where. A separate list lets this map have its own."
    )
    box.setDetailedText("\n".join(f"{maps.name(number)} (map {number})" for number in users))
    roles = QMessageBox.ButtonRole
    separate = box.addButton("Make a separate list", roles.AcceptRole)
    everywhere = box.addButton(f"Change all {len(users)}", roles.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(separate)
    separate.setMinimumWidth(separate.sizeHint().width() + 2 * L)
    box.exec()
    return {separate: SEPARATE, everywhere: EVERYWHERE}.get(box.clickedButton())
