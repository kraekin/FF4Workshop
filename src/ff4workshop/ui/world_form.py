"""The page for a world map: whose way to show, and the random battles of each area."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.data_refs import WORLD_GROUP, WORLD_PICTURE, DataRef
from ff4workshop.model.maps import WORLD_COUNT, GameMap
from ff4workshop.services.checks import Problem
from ff4workshop.services.details import describe_map
from ff4workshop.services.maps import WORLDS, Maps
from ff4workshop.services.world_battles import Area, WorldBattles
from ff4workshop.services.world_rules import NAMES, PLACES, UNDERGROUND, Vehicle, vehicles
from ff4workshop.ui.fields import SearchCombo, narrow_combo, show_number
from ff4workshop.ui.kit import L, M, mark, set_margins
from ff4workshop.ui.map_form import Apply, problem_text
from ff4workshop.ui.side_panels import Technical


class WorldForm(QScrollArea):
    vehicle_chosen = Signal(object)
    data_wanted = Signal(object)
    areas_changed = Signal()
    """The chosen area is another one, or the areas should be shown or hidden."""

    def __init__(self, apply: Apply) -> None:
        super().__init__()
        self._apply = apply
        self._maps: Maps | None = None
        self._battles: WorldBattles | None = None
        self._world = 0
        self._chosen: dict[int, tuple[int, int]] = {}
        """For each world, the tile whose area is shown."""
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._build()

    def _build(self) -> None:
        body = QWidget()
        page = set_margins(QVBoxLayout(body), L, L)
        self.name = mark(QLabel(), role="heading")
        self.problems = mark(QLabel(wordWrap=True), role="error")
        page.addWidget(self.name)
        page.addWidget(self.problems)
        self.vehicle = narrow_combo()
        self.vehicle.activated.connect(self._choose_vehicle)
        self.legend = mark(QLabel(wordWrap=True), role="hint")
        page.addLayout(_form(("Walkable shows", self.vehicle), self.legend))

        self.edit_graphics = QPushButton("Edit graphics")
        self.edit_graphics.setToolTip("Draw on the tiles of this world map, and change its colours")
        self.edit_graphics.clicked.connect(
            lambda: self.data_wanted.emit(DataRef(WORLD_PICTURE, self._world))
        )
        page.addWidget(self.edit_graphics, 0, Qt.AlignmentFlag.AlignLeft)
        page.addWidget(mark(QLabel("Random battles"), role="heading"))
        self.area = QLabel(wordWrap=True)
        self.rate = QSpinBox(maximum=255, keyboardTracking=False)
        self.rate.setSpecialValueText("Never")
        self.rate.setSuffix(" in 256 steps")
        self.rate.setToolTip(
            "How often a battle starts, on tiles that allow random battles. The game uses 7 to 10."
        )
        self.rate.valueChanged.connect(self._set_rate)
        self.group = SearchCombo()
        self.group.activated.connect(self._set_group)
        self.open_group = QPushButton("Open the battles")
        self.open_group.setToolTip("Show this list in the window for battles")
        self.open_group.clicked.connect(self._open_group)
        self.once = mark(QLabel(wordWrap=True), role="hint")
        self.show_areas = QCheckBox("Show the areas on the map")
        self.show_areas.toggled.connect(lambda: self.areas_changed.emit())
        page.addWidget(self.area)
        page.addLayout(_form(("Battles", self.rate), ("Monsters", self.group),
                             ("", self.open_group), self.once))  # fmt: skip
        page.addWidget(self.show_areas)

        self.places_title = mark(QLabel("Special places"), role="heading")
        self.places = mark(QLabel(wordWrap=True), role="hint")
        page.addWidget(self.places_title)
        page.addWidget(self.places)
        self.technical = Technical()
        page.addWidget(self.technical)
        page.addStretch(1)
        self.setWidget(body)

    def set_project(self, maps: Maps) -> None:
        self._maps, self._battles = maps, WorldBattles(maps)
        self._chosen = {}
        self.refresh_names()

    def refresh_names(self) -> None:
        self._groups = [self._battles.group_names(world) for world in range(WORLD_COUNT)]

    def load(self, game_map: GameMap) -> None:
        world = self._world = game_map.world
        self.name.setText(game_map.name)
        ways = vehicles(world)
        if [self.vehicle.itemData(i) for i in range(self.vehicle.count())] != list(ways):
            self.vehicle.clear()
            for vehicle in ways:
                self.vehicle.addItem(NAMES[vehicle], vehicle)
            self.vehicle_chosen.emit(Vehicle.FOOT)
        self._show_legend()
        places = PLACES[world]
        for label in (self.places_title, self.places):
            label.setVisible(bool(places))
        self.places.setText("\n".join(f"{p.x}, {p.y}: {p.text}." for p in places))
        self.technical.set_rows(describe_map(self._maps, game_map).technical)
        self._load_area()

    def show_problems(self, problems: list[Problem]) -> None:
        self.problems.setVisible(bool(problems))
        self.problems.setText(problem_text(problems))

    # Vehicles

    def _show_legend(self) -> None:
        on_foot = self.vehicle.currentData() is Vehicle.FOOT
        self.legend.setText(
            "Turn on Walkable (W). Red cannot be crossed. "
            + ("Blue is a second level." if on_foot else "Green is where you can get out.")
        )

    def _choose_vehicle(self) -> None:
        self._show_legend()
        self.vehicle_chosen.emit(self.vehicle.currentData())

    # Battles

    def show_tile(self, x: int, y: int) -> None:
        """Show the area that a tile is in."""
        self._chosen[self._world] = (x, y)
        self._load_area()
        self.areas_changed.emit()

    @property
    def chosen_area(self) -> Area | None:
        return self._battles.area_at(self._world, *self._chosen.get(self._world, (0, 0)))

    @property
    def shown_areas(self) -> list[Area]:
        return self._battles.areas(self._world) if self.show_areas.isChecked() else []

    def _load_area(self) -> None:
        area, name = self.chosen_area, WORLDS[self._world].lower()
        for field in (self.rate, self.group, self.open_group):
            field.setEnabled(area is not None)
        if area is None:
            self.area.setText(f"The {name} has no battle areas this far out. Use another part.")
            return
        x, y, width, height = area.tiles
        self.area.setText(
            f"Columns {x} to {x + width - 1}, rows {y} to {y + height - 1}. "
            "Click another part of the map to see its area."
        )
        rate, group = self._battles.rate(area), self._battles.group(area)
        show_number(self.rate, rate)
        self.group.set_names(self._groups[self._world])
        self.group.show_value(group)
        self.group.setEnabled(rate > 0)
        lines = [
            f"{battle}: {chance / 2.56:.0f}%"
            for battle, chance in self._battles.battles(group, self._world)
        ]
        self.group.setToolTip("\n".join(lines) if rate else "No battles start here")
        self.once.setText(
            f"Battles start equally often in the whole {name}."
            if self._world >= UNDERGROUND
            else "Other areas can use the same monsters."
        )

    def _open_group(self) -> None:
        self.data_wanted.emit(DataRef(WORLD_GROUP, self._battles.group(self.chosen_area)))

    def _set_rate(self, rate: int) -> None:
        area = self.chosen_area
        self._apply(lambda: self._battles.set_rate(area, rate))

    def _set_group(self) -> None:
        group, area = self.group.currentData(), self.chosen_area
        if group is not None and group != self._battles.group(area):
            self._apply(lambda: self._battles.set_group(area, group))


def _form(*rows: tuple[str, QWidget] | QWidget) -> QFormLayout:
    form = set_margins(QFormLayout(), 0, M)
    form.setHorizontalSpacing(L)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    for row in rows:
        if isinstance(row, tuple):
            form.addRow(*row)
        else:
            form.addRow(row)
    return form
