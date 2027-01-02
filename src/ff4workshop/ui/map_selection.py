"""What is selected on the map, and what the panels show about it, for the map view."""

from ff4workshop.model.maps import GameTrigger, MapObject
from ff4workshop.services.details import describe, describe_map
from ff4workshop.services.events import Script
from ff4workshop.services.game_triggers import map_for
from ff4workshop.services.object_editing import counterpart
from ff4workshop.services.object_groups import describe_group
from ff4workshop.ui.map_mouse import EVENTS, OBJECTS, TILES


class MapSelection:
    """A part of MapView. It uses the view's canvas, lists, panels and script tools."""

    def _clear_selection(self) -> None:
        self.canvas.select_object(None)
        self.top.objects.select(None)
        self.top.scripts.select(None)
        self.scripts.open(None)
        self.bottom.show_details(describe_map(self.maps, self.scene.map))
        self.objects.changed.emit()

    def show_object(self, item: MapObject | None, *, scroll: bool = True) -> None:
        """Select something on the map, or nothing."""
        if item is None:
            self._clear_selection()
            if self.last_cell and self.mode != TILES:
                self.canvas.select_cell(*self.last_cell)
            return
        self.canvas.select_object(item)
        if scroll:
            self.canvas.show_cell(item.x, item.y)
        self.top.objects.select(item)
        if self.mode == OBJECTS:
            self.bottom.show_object(item, self.events, self._problems)
        else:
            self.bottom.show_details(describe(self.maps, item))
        self.objects.changed.emit()
        if self.mode == EVENTS:
            self.top.scripts.select(item)
            scripts = self.events.on_map(self.scene.map)
            self.scripts.open(next((script for script in scripts if script.source == item), None))

    def show_group(self, items: list[MapObject]) -> None:
        """Select several things on the map."""
        self.canvas.select_group(items)
        self.top.objects.select(None)
        self.bottom.show_details(describe_group(items))
        self.objects.changed.emit()

    def _show_again(
        self,
        selected: MapObject | None,
        before: tuple[MapObject, ...],
        after: tuple[MapObject, ...],
    ) -> None:
        """Select the same thing after a change. The open script must never belong to another."""
        source = self.scripts.source
        if isinstance(source, GameTrigger):
            self.show_script(self.events.script_of(source))
        elif selected in after:
            self.show_object(selected, scroll=self.mode != EVENTS)
        elif source is not None:
            self.show_object(counterpart(source, before, after), scroll=False)
        elif self.scripts.script:
            self.scripts.open(self.events.script_alone(self.scripts.event))

    def show_script(self, script: Script) -> None:
        """Open what someone or a tile runs, or what the game runs by itself."""
        if not isinstance(script.source, GameTrigger):
            self.show_object(script.source)
            return
        self.canvas.select_object(None)
        self.top.objects.select(None)
        self.top.scripts.select(script.source)
        self.scripts.open(script)

    def open_event(self, event: int) -> None:
        """Show an event that nothing on a map runs, with its conditions if it has any."""
        trigger = self.events.trigger_with(event)
        if trigger is None:
            self.scripts.open(self.events.script_alone(event))
            return
        self.open_map(map_for(trigger, self.scene.map.number))
        script = self.events.script_of(trigger)
        self.show_script(script)
        events = [clause.event for clause in script.clauses]
        self.scripts.choose(events.index(event), ())

    def show_steps(self) -> None:
        """Show what is chosen in the script, and where it moves someone on the map."""
        self.event_panel.refresh()
        self.bottom.show_events(self.scripts.current is not None and self.mode == EVENTS)
        walks = self.scripts.walks() if self.scene else []
        self.canvas.set_walks(walks)
        for walk in walks[-1:]:
            self.canvas.show_cell(*walk.now[0])
