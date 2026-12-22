"""Asking what to do before painting on something that other maps use too."""

from PySide6.QtWidgets import QMessageBox, QWidget

from ff4workshop.model.maps import GameMap
from ff4workshop.services.map_editing import LAYER_NAMES, MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.ui.kit import L

SEPARATE, EVERYWHERE = "separate", "everywhere"


def ask_shared(
    parent: QWidget, maps: Maps, editor: MapEditor, game_map: GameMap, layer: int, free: int
) -> str | None:
    """Return SEPARATE, EVERYWHERE, or None to leave everything as it is."""
    uses = editor.uses(game_map.number, layer)
    name, cost = LAYER_NAMES[layer], editor.separate_cost(game_map.number, layer)
    box = QMessageBox(parent)
    box.setWindowTitle("FF4Workshop")
    box.setIcon(QMessageBox.Icon.Question)
    box.setText(f"This {name} is shared. It is used in {len(uses)} places.")
    text = f"A separate copy for this map takes {cost:,} bytes. {max(free, 0):,} are free."
    if cost > free:
        text += (
            "\n\nThat is too much for the original ROM size. You could still paint, but not "
            "test or export until another map gets smaller. A later version can expand the ROM."
        )
    box.setInformativeText(text)
    box.setDetailedText(
        "\n".join(f"{maps.name(use.map)} (map {use.map}), {LAYER_NAMES[use.layer]}" for use in uses)
    )
    roles = QMessageBox.ButtonRole
    separate = box.addButton("Make a separate copy", roles.AcceptRole)
    everywhere = box.addButton(f"Change all {len(uses)}", roles.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(separate)
    # The default button has bolder text, which the box does not plan for.
    separate.setMinimumWidth(separate.sizeHint().width() + 2 * L)
    box.exec()
    return {separate: SEPARATE, everywhere: EVERYWHERE}.get(box.clickedButton())
