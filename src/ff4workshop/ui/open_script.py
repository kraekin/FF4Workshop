"""What is open in the script drawer: the script, the case and the steps that are chosen."""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.errors import DataError
from ff4workshop.model.maps import GameTrigger, Source
from ff4workshop.model.scripts import NOTHING, Block, EventScript, Spot
from ff4workshop.services import step_editing
from ff4workshop.services.event_editing import EventEditor
from ff4workshop.services.events import Clause, Events, Script
from ff4workshop.services.paths import Walk, walks
from ff4workshop.services.step_checks import StepChecks
from ff4workshop.services.step_fields import Context
from ff4workshop.services.step_flow import map_after

if TYPE_CHECKING:
    from ff4workshop.ui.map_view import MapView


class OpenScript(QObject):
    hint = Signal(str)
    chosen = Signal()
    """Other steps are chosen, or the script has changed."""
    opened = Signal()
    """Another script is open, or the same one after a change."""
    text_wanted = Signal(object)
    data_wanted = Signal(object)
    event_wanted = Signal(int)
    """Another event should be shown in the drawer."""

    def __init__(self, view: "MapView") -> None:
        super().__init__(view)
        self._view = view
        self.editor: EventEditor | None = None
        self._checks: StepChecks | None = None
        self.script: Script | None = None
        self.clause = 0
        """Which of the script's events is worked on."""
        self.spots: tuple[Spot, ...] = ()
        """The chosen steps. None of them means the event as a whole."""
        self.clipboard: tuple[Block, ...] = ()
        self._agreed: set[object] = set()
        """Shared events and scripts that the user wants to change everywhere."""

    def load(self, editor: EventEditor, original: Events) -> None:
        self.editor, self._checks = editor, StepChecks(editor.events, original)
        self._agreed.clear()
        self.clipboard = ()
        self.open(None)

    # State

    @property
    def number(self) -> int:
        return self._view.scene.map.number

    @property
    def window(self) -> QWidget:
        """Where questions about the script belong."""
        return self._view.drawer.window()

    @property
    def source(self) -> Source | None:
        return self.script.source if self.script else None

    @property
    def current(self) -> Clause | None:
        return self.script.clauses[self.clause] if self.script and self.script.clauses else None

    @property
    def event(self) -> int:
        return self.current.event if self.current else NOTHING

    @property
    def steps(self) -> EventScript | None:
        """The event in the form that can be edited, if it can be read."""
        return self.steps_of(self.event)

    def steps_of(self, event: int) -> EventScript | None:
        try:
            return self.editor.events.script(event) if event else None
        except DataError:
            return None

    def open(self, script: Script | None) -> None:
        """Work on a script. The chosen steps stay chosen if it is the same one."""
        if script is None or self.script is None or _key(script) != _key(self.script):
            self.clause, self.spots = 0, ()
        self.script = script
        self.clause = min(self.clause, max(len(script.clauses) - 1, 0)) if script else 0
        self.spots = tuple(spot for spot in self.spots if self._exists(spot))
        self.opened.emit()
        self.chosen.emit()

    def _exists(self, spot: Spot) -> bool:
        script = self.steps
        if script is None or spot[0] >= len(script.parts):
            return False
        if len(spot) == 1:
            return True
        part = script.parts[spot[0]]
        return spot[1] < len(part) and (len(spot) == 2 or spot[2] < len(part[spot[1]].commands))

    def choose(self, clause: int, spots: Sequence[Spot]) -> None:
        self.clause, self.spots = clause, tuple(spots)
        self.chosen.emit()

    @property
    def real_spots(self) -> tuple[Spot, ...]:
        """The chosen steps, without headings."""
        return tuple(spot for spot in self.spots if len(spot) > 1)

    def problems(self, clause: Clause) -> dict[Spot, str]:
        if self.steps_of(clause.event) is None:
            return {}
        return self._checks.of(clause.event, self.number, self.script.lines)

    def walks(self) -> list[Walk]:
        """Where the chosen step moves somebody on the map that is shown."""
        if len(self.real_spots) != 1 or self.steps is None:
            return []
        if self.map_of(self.real_spots[0]) != self.number:
            return []
        return walks(self.editor.events, self.steps, self.number, self.source, self.real_spots[0])

    def map_of(self, spot: Spot) -> int | None:
        """The map where a step happens."""
        flow = self.editor.events.flow(self.event, self.number)
        return next((here for at, _, here in flow if at[: len(spot)] == spot), self.number)

    def context(self, spot: Spot | None = None) -> Context:
        """What can be chosen for a step, or for a new one after the chosen step."""
        here: int | None = self.number
        if spot is not None:
            here = self.map_of(spot)
        elif self.steps is not None:
            place = step_editing.after(self.steps, self.spots[-1] if self.spots else None)
            for at, command, there in self.editor.events.flow(self.event, self.number):
                if at[:2] < place and at[0] == place[0]:
                    here = map_after(command, there, self.editor.maps)
                elif at[:2] == place:
                    here = there
                    break
        return Context(self.editor.events, here, self.script.lines if self.script else ())


def _key(script: Script) -> object:
    """The same for a script before and after a change."""
    item = script.source
    if item is None:
        return script.clauses[0].event if script.clauses else None
    return type(item), item.script if isinstance(item, GameTrigger) else item.index
