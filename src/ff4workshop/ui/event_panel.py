"""The panel for what is chosen in the script drawer: a step, several steps or a whole event."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from ff4workshop.model.scripts import Spot
from ff4workshop.model.texts import TextRef
from ff4workshop.services.step_text import Step
from ff4workshop.ui.clause_form import ClauseForm
from ff4workshop.ui.event_tools import EventTools
from ff4workshop.ui.kit import set_margins
from ff4workshop.ui.step_form import StepForm


class EventPanel(QScrollArea):
    def __init__(self, tools: EventTools) -> None:
        super().__init__()
        self._tools = tools
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(262)
        self.step, self.clause = StepForm(tools), ClauseForm(tools)
        body = QWidget()
        layout = set_margins(QVBoxLayout(body), 0, 0)
        layout.addWidget(self.step)
        layout.addWidget(self.clause)
        self.step.hide()
        self.setWidget(body)
        self._chosen: object = None

    def refresh(self) -> None:
        """Show what is chosen now."""
        tools, spots = self._tools, self._tools.real_spots
        if tools.current is None:
            # In its own window the panel stays, and must not show an old step.
            self.step.hide()
            self.clause.hide()
            return
        on_step = bool(spots) and tools.steps is not None
        # The one that goes away first, or the panel would have to fit both for a moment.
        for form, shown in ((self.step, on_step), (self.clause, not on_step)):
            if not shown:
                form.hide()
        if on_step:
            problem = tools.problems(tools.current).get(spots[0], "") if len(spots) == 1 else ""
            self.step.load(spots, problem, self._says(spots[0]))
            self.step.show()
        else:
            self.clause.load()
            self.clause.show()
        chosen = tools.script.name, tools.clause, spots
        if chosen != self._chosen:
            self._chosen = chosen
            self.verticalScrollBar().setValue(0)

    def _says(self, spot: Spot) -> TextRef | None:
        """The text that a step shows."""
        tools = self._tools
        steps = tools.editor.events.steps(
            tools.event, tools.editor.maps.get(tools.number), tools.script.lines
        )
        return next((step.says for step in _all(steps) if step.spot == spot), None)


def _all(steps: tuple[Step, ...]) -> list[Step]:
    return [inner for step in steps for inner in (step, *_all(step.children))]
