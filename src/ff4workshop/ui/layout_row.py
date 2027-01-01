"""The row on the Map page that says who else uses a layout."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QToolButton, QWidget

from ff4workshop.model.maps import GameMap
from ff4workshop.services.map_editing import LAYER_NAMES, MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.ui.kit import M, set_margins


class LayoutRow(QWidget):
    """Says who else uses a layout, and offers a separate copy."""

    separate = Signal(int)
    open_map = Signal(int)

    def __init__(self, layer: int) -> None:
        super().__init__()
        self._layer = layer
        self.uses = QToolButton(popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        self.uses.setMenu(QMenu(self.uses))
        self.button = QPushButton()
        self.button.clicked.connect(lambda: self.separate.emit(self._layer))
        row = set_margins(QHBoxLayout(self), 0, M)
        row.addWidget(self.uses)
        row.addWidget(self.button)
        row.addStretch(1)

    def load(self, maps: Maps, editor: MapEditor, game_map: GameMap, present: bool) -> None:
        uses = editor.uses(game_map.number, self._layer) if present else []
        others = [use for use in uses if (use.map, use.layer) != (game_map.number, self._layer)]
        self.uses.setVisible(bool(others))
        self.uses.setText(f"Shared by {len(uses)}")
        self.uses.setToolTip("Painting on this layer changes all of these. Click to see them.")
        menu = self.uses.menu()
        menu.clear()
        for use in others:
            action = menu.addAction(f"{maps.name(use.map)}, {LAYER_NAMES[use.layer]}")
            action.triggered.connect(lambda _, number=use.map: self.open_map.emit(number))
        self.button.setText("Separate copy" if present else "Add layer")
        self.button.setEnabled(bool(others) or not present)
        self.button.setToolTip(
            "Only this map uses this layout"
            if present and not others
            else "Give this map its own copy, so that painting changes no other map"
            if present
            else "Give this map a layer 2, filled with the first tile"
        )
