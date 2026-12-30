"""Editing the script that is open in the drawer: its steps, and what decides which event runs."""

from collections.abc import Callable, Sequence

from PySide6.QtWidgets import QInputDialog

from ff4workshop.errors import DataError
from ff4workshop.model.maps import EventTrigger, GameTrigger, Npc
from ff4workshop.model.scripts import NOTHING, Block, Choice, Spot
from ff4workshop.services import step_editing
from ff4workshop.services.event_editing import NAME_LENGTH
from ff4workshop.services.step_fields import MAP_LINE, with_place
from ff4workshop.services.step_kinds import Kind
from ff4workshop.services.texts import Texts
from ff4workshop.ui.event_questions import ask_expand, ask_shared_choices, ask_shared_event
from ff4workshop.ui.open_script import OpenScript
from ff4workshop.ui.place_dialog import PlaceDialog
from ff4workshop.ui.shared_question import EVERYWHERE, EXPAND

Work = Callable[[int], Sequence[Spot] | None]


class EventTools(OpenScript):
    # Steps

    def add(self, kind: Kind) -> None:
        """Put a new step after the chosen one."""
        data = kind.start(self.context())
        if kind.id == "map":
            data = self._ask_place(with_place(data, self.number, 0, 0, 2))
            if data is None:
                return
        self._insert([Block((self.editor.command(data),))])

    def _insert(self, blocks: Sequence[Block]) -> None:
        spot = max(self.spots) if self.spots else None
        self._change_event("Add step", lambda event: self.editor.add(event, spot, blocks))

    def change(self, data: bytes) -> None:
        """Give the chosen step other bytes."""
        spot = self.real_spots[0]
        if data != self.steps.command(spot).data:
            self._change_event("Change step", lambda event: self.editor.change(event, spot, data))

    def set_times(self, times: int) -> None:
        spot = self.real_spots[0]
        if times != step_editing.times_of(self.steps, spot):
            self._change_event(
                "Change step", lambda event: self.editor.set_times(event, spot, times)
            )

    def say_new_line(self, texts: Texts, number: int) -> None:
        """Write a new line for a map, and say it in the chosen step."""
        spot, made = self.real_spots[0], []

        def work(event: int) -> None:
            made.append(texts.add_line(number))
            self.editor.change(event, spot, bytes((MAP_LINE, made[0].line)))

        self._change_event("Write a new line", work)
        if made:
            self.text_wanted.emit(made[0])

    def choose_place(self) -> None:
        data = self._ask_place(self.steps.command(self.real_spots[0]).data)
        if data is not None:
            self.change(data)

    def _ask_place(self, data: bytes) -> bytes | None:
        dialog = PlaceDialog(self.window, self.editor.maps, data)
        chosen = dialog.exec() == PlaceDialog.DialogCode.Accepted
        dialog.deleteLater()
        return dialog.data if chosen else None

    def delete(self) -> None:
        """Delete the chosen steps, or the whole case if that is chosen."""
        spots = self.real_spots
        if not spots:
            self.delete_case()
            return
        first = min(spots)
        above = (*first[:-1], first[-1] - 1) if first[-1] else ()

        def work(event: int) -> Sequence[Spot]:
            self.editor.delete(event, spots)
            if len(above) == 3:
                part, block, _ = above
                left = self.editor.events.script(event).parts[part][block].commands
                # What is alone now has no place inside of a group any more.
                return (above if len(left) > 1 else above[:2],)
            return (above,) if above else ()

        self._change_event("Delete step", work)

    def copy(self) -> None:
        if self.real_spots:
            self.clipboard = step_editing.copied(self.steps, self.real_spots)
            count = len(self.clipboard)
            self.hint.emit(f"Copied {count} step{'s' * (count != 1)}")
            self.chosen.emit()

    def cut(self) -> None:
        self.copy()
        self.delete()

    def paste(self) -> None:
        if self.clipboard:
            self._insert(self.clipboard)

    def duplicate(self) -> None:
        if self.real_spots:
            self._insert(step_editing.copied(self.steps, self.real_spots))

    def may_move(self, by: int) -> bool:
        if self.real_spots:
            return step_editing.may_move(self.steps, self.real_spots, by)
        return self._may_move_case(by)

    def move(self, by: int) -> None:
        if not self.may_move(by):
            return
        spots = self.real_spots
        if spots:
            self._change_event("Move step", lambda event: self.editor.move(event, spots, by))
        else:
            self._move_case(by)

    def may_join(self) -> bool:
        return bool(self.steps) and step_editing.may_join(self.steps, self.real_spots)

    def join(self) -> None:
        spots = self.real_spots
        self._change_event("Join steps", lambda event: self.editor.join(event, spots))

    def may_split(self) -> bool:
        spots = self.real_spots
        return len(spots) == 1 and len(self.steps.block(spots[0]).commands) > 1

    def split(self) -> None:
        spot = self.real_spots[0]
        self._change_event("Split steps", lambda event: self.editor.split(event, spot))

    # What decides which event runs

    @property
    def choices(self) -> list[Choice]:
        return list(self.editor.choices(self.source))

    def set_event(self, event: int) -> None:
        if event != self.event:
            self._change_choice(lambda choice: Choice(event, choice.conditions), "Change event")

    def set_conditions(self, conditions: Sequence[tuple[int, bool]]) -> None:
        self._change_choice(
            lambda choice: Choice(choice.event, tuple(conditions)), "Change conditions"
        )

    def _change_choice(self, change: Callable[[Choice], Choice], name: str) -> None:
        choices = self.choices
        choices[self.clause] = change(choices[self.clause])
        self._set_choices(choices, name, self.clause)

    def free_switch(self) -> int:
        """The switch that a new condition starts with."""
        try:
            return self.editor.free_switch()
        except DataError:
            return 0

    def add_case(self) -> None:
        """Let another event run while a switch is on. It goes before the chosen one."""
        choices = self.choices
        choices.insert(self.clause, Choice(NOTHING, ((self.free_switch(), True),)))
        self._set_choices(choices, "Add case", self.clause)

    def may_delete_case(self) -> bool:
        return bool(self.source and self.current and self.current.conditions)

    def delete_case(self) -> None:
        if self.may_delete_case():
            choices = self.choices
            del choices[self.clause]
            self._set_choices(choices, "Delete case", max(self.clause - 1, 0))

    def _may_move_case(self, by: int) -> bool:
        if not self.may_delete_case():
            return False
        to = self.clause + by
        return 0 <= to < len(self.script.clauses) and bool(self.script.clauses[to].conditions)

    def _move_case(self, by: int) -> None:
        choices = self.choices
        choices.insert(self.clause + by, choices.pop(self.clause))
        self._set_choices(choices, "Move case", self.clause + by)

    def _set_choices(self, choices: list[Choice], name: str, chosen: int) -> None:
        alone = self._alone()
        if alone is None:
            self.open(self.script)
            return

        def work() -> None:
            self.editor.set_choices(self.number, self.source, choices, alone=alone, name=name)

        self._do(name, work, chosen, ())

    def set_line(self, which: int, line: int) -> None:
        npc = self.source
        self._do(
            "Change what a character says",
            lambda: self.editor.set_line(self.number, npc, which, line), self.clause, self.spots,
        )  # fmt: skip

    # Whole events

    def new_event(self, *, copy: bool = False) -> None:
        """Make a new event, and let it run here."""
        like, room = self.event if copy else None, self._room_for_event()
        alone = self._alone() if room is not None else None
        if alone is None:
            return

        def work() -> None:
            self._make_room(room)
            self._put(self.editor.new_event(like, place=self.number), alone)

        self._do("Copy event" if copy else "Add event", work, self.clause, ())

    def rename(self) -> None:
        event, name = self.event, self.editor.events.name(self.event)
        dialog = QInputDialog(self.window)
        dialog.setWindowTitle("Rename event")
        dialog.setLabelText("Name (only shown in FF4Workshop)")
        dialog.setTextValue(name)
        dialog.resize(380, dialog.sizeHint().height())
        if dialog.exec():
            new = dialog.textValue().strip()[:NAME_LENGTH]
            if new != name:
                self._do(
                    "Rename event", lambda: self.editor.set_name(event, new),
                    self.clause, self.spots,
                )  # fmt: skip
        dialog.deleteLater()

    def _room_for_event(self) -> bool | None:
        """Whether the ROM must be expanded for a new event. None means the user said no."""
        full = not any(True for _ in self.editor.uses.free_events())
        if not full or self.editor.session.expanded:
            return False
        return True if ask_expand(self.window) else None

    def _make_room(self, expand: bool | None) -> None:
        if expand:
            self.editor.session.set_expanded(True)

    def _put(self, event: int, alone: bool) -> None:
        """Let the chosen case run another event."""
        choices = self.choices
        choices[self.clause] = Choice(event, choices[self.clause].conditions)
        self.editor.set_choices(self.number, self.source, choices, alone=alone)

    # Doing it

    def _alone(self) -> bool | None:
        """Whether only this character or tile changes. None means the user wants to stop."""
        item = self.source
        if item is None:
            return False
        key = (type(item), item.number if isinstance(item, Npc) else item.script)
        others = self.editor.sharers(self.number, item)
        if not others or key in self._agreed:
            return False
        what = "What this tile does" if isinstance(item, EventTrigger) else self.script.name
        answer = ask_shared_choices(self.window, what, others)
        if answer == EVERYWHERE:
            self._agreed.add(key)
        return None if answer is None else answer != EVERYWHERE

    def _change_event(self, name: str, work: Work) -> None:
        """Change the event, or a new copy of it if others run it too."""
        event, copy, room, alone = self.event, False, False, False
        if event == NOTHING:
            # Nothing cannot be changed, so this needs an event first.
            if self.source is None:
                return
            copy, room = True, self._room_for_event()
        else:
            others = self.editor.others_that_run(event, self.number, self.source)
            if others and event not in self._agreed:
                full = not any(True for _ in self.editor.uses.free_events())
                answer = ask_shared_event(
                    self.window, self.editor.events.name(event), others,
                    may_copy=self.source is not None,
                    expand=full and not self.editor.session.expanded,
                )  # fmt: skip
                if answer is None:
                    self.open(self.script)
                    return
                if answer == EVERYWHERE:
                    self._agreed.add(event)
                copy, room = answer != EVERYWHERE, answer == EXPAND
        if copy:
            alone = self._alone() if room is not None else None
        if alone is None:
            self.open(self.script)
            return

        def edit() -> None:
            target = event
            if copy:
                self._make_room(room)
                target = self.editor.new_event(event or None, place=self.number)
                self._put(target, alone)
            self.spots = tuple(work(target) or self.spots)

        self._do(name, edit, self.clause, None)

    def _do(
        self, name: str, work: Callable[[], None], clause: int, spots: tuple[Spot, ...] | None
    ) -> None:
        """Make one undo step of it, and show the result with these steps chosen."""
        number, item, before = self.number, self.source, (self.clause, self.spots)

        def edit() -> None:
            with self.editor.session.step(name, number):
                work()
            self.clause = clause
            if spots is not None:
                self.spots = spots

        view = self._view
        if not view.edit(edit):
            self.clause, self.spots = before
        placed = item is not None and not isinstance(item, GameTrigger)
        found = view.objects.editor.find(number, item) if placed else None
        if found is not None and found != view.canvas.selected_object:
            view.show_object(found, scroll=False)
