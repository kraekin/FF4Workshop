"""The cutscenes of a project: making, copying, changing and deleting them."""

from collections.abc import Callable
from functools import lru_cache
from operator import is_

from ff4workshop.codecs.cutscene import pack_cutscene, unpack_cutscene
from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import CUTSCENE_COUNT, ORIGINAL_CUTSCENES, Cutscene
from ff4workshop.model.data_refs import CUTSCENE, DataRef
from ff4workshop.services.cutscenes.checks import problems
from ff4workshop.services.cutscenes.choice_lists import ChoiceLists
from ff4workshop.services.cutscenes.editing import new_cutscene
from ff4workshop.services.cutscenes.limits import Problem
from ff4workshop.services.cutscenes.names import is_own, is_there, new_name, new_numbers, title
from ff4workshop.services.cutscenes.originals import ORIGINALS, original
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.cutscenes.setting_list import settings_of, values_of
from ff4workshop.services.cutscenes.settings import Setting
from ff4workshop.services.cutscenes.showing import FULL_SCREEN
from ff4workshop.services.cutscenes.zoom import Zoom, zoom_of
from ff4workshop.services.events import Events
from ff4workshop.services.use import Use

_BARON = 102 * 16, 158 * 16
"""A new cutscene begins above the Kingdom of Baron."""
_SOURCES = ("eventScript", "moreEvents", "eventNames")
_read = lru_cache(64)(unpack_cutscene)


class CutsceneBook:
    def __init__(self, events: Events) -> None:
        self.events = events
        self.session = events.maps.session
        self.zoom: Zoom = zoom_of(self.session.rom)
        self.pictures = CutscenePictures(self.session)
        self.lists = ChoiceLists(events)
        self.settings = values_of(self.session)
        self._uses: dict[int, list[Use]] = {}
        self._read_from: tuple = ()
        self._checked: tuple[Cutscene, tuple[Problem, ...]] | None = None

    # Reading

    def numbers(self) -> list[int]:
        """Those that were made in the editor."""
        return new_numbers(self.session)

    @property
    def originals(self) -> tuple[int, ...]:
        """Those of the original game that have a timeline."""
        return ORIGINALS

    @property
    def full_screen(self) -> tuple[int, ...]:
        """Programs of the original game that show a picture of their own."""
        return tuple(sorted(FULL_SCREEN))

    @property
    def others(self) -> tuple[int, ...]:
        """Programs that change something on a map, or only a value."""
        known = {*ORIGINALS, *FULL_SCREEN}
        return tuple(n for n in range(ORIGINAL_CUTSCENES) if n not in known)

    def is_original(self, number: int) -> bool:
        return number < ORIGINAL_CUTSCENES

    def has_timeline(self, number: int) -> bool:
        """The others are programs with some values that can be set."""
        return not self.is_original(number) or number in ORIGINALS

    def is_changed(self, number: int) -> bool:
        """Whether an original one is different now."""
        if not self.has_timeline(number):
            return any(self.settings.is_changed(one.key) for one in settings_of(number))
        return self.is_original(number) and is_own(self.session, number)

    def exists(self, number: int | None) -> bool:
        """Whether the window can show it."""
        return number is not None and is_there(self.session, number)

    def title(self, number: int) -> str:
        return title(self.session, number)

    def scene(self, number: int) -> Cutscene:
        data = self.session.entries("cutscenes")[number]
        return _read(data) if data else original(number)

    def problems(self, scene: Cutscene) -> tuple[Problem, ...]:
        if self._checked is None or self._checked[0] != scene:
            self._checked = scene, problems(self.pictures, scene)
        return self._checked[1]

    def uses(self, number: int) -> list[Use]:
        """The events that play a cutscene."""
        sources = tuple(map(self.session.entries, _SOURCES))
        if not self._read_from or not all(map(is_, sources, self._read_from)):
            self._uses, self._read_from = {}, sources
            for event in self.events.numbers:
                played = {
                    command.data[1]
                    for command in self.events.commands(event, everything=True)
                    if command.key == "cinematic"
                }
                for one in played:
                    use = Use(self.events.name(event), event=event)
                    self._uses.setdefault(one, []).append(use)
        return self._uses.get(number, [])

    # Changing

    def put(self, number: int, scene: Cutscene, name: str, merge: object = None) -> None:
        """Store another version. Changes with the same mark are one step for undo."""
        merge = None if merge is None else (CUTSCENE, number, merge)
        # The game plays its own version for as long as nothing is different.
        same = number in ORIGINALS and scene == original(number)
        with self.session.step(name, DataRef(CUTSCENE, number), merge=merge):
            self.session.set_entry("cutscenes", number, b"" if same else pack_cutscene(scene))

    def put_back(self, number: int) -> None:
        """Play the version of the original game again."""
        with self.session.step("Put back the original cutscene", DataRef(CUTSCENE, number)):
            if self.has_timeline(number):
                self.session.set_entry("cutscenes", number, b"")
                return
            for setting in settings_of(number):
                self.settings[setting.key] = setting.value

    def set(self, number: int, setting: Setting, value: int) -> None:
        """Change a value of a cutscene that has no timeline."""
        place = DataRef(CUTSCENE, number)
        with self.session.step("Change the cutscene", place, merge=(place, setting.key)):
            self.settings[setting.key] = value

    def change(self, number: int, work: Callable[[Cutscene], Cutscene], name: str) -> None:
        self.put(number, work(self.scene(number)), name)

    def rename(self, number: int, name: str) -> None:
        name = name.strip()
        text = "" if name == new_name(number) else name
        with self.session.step("Rename a cutscene", DataRef(CUTSCENE, number)):
            self.session.set_entry("cutsceneNames", number, text.encode("utf-8"))

    def new(self, scene: Cutscene | None = None, name: str = "") -> int:
        """Add a cutscene, and give its number."""
        entries = self.session.entries("cutscenes")
        free = (n for n in range(ORIGINAL_CUTSCENES, CUTSCENE_COUNT) if not entries[n])
        number = next(free, None)
        if number is None:
            most = CUTSCENE_COUNT - ORIGINAL_CUTSCENES
            raise DataError(f"There are {most} new cutscenes already, and no room for more")
        with self.session.step("New cutscene", DataRef(CUTSCENE, number)):
            self.put(number, scene or new_cutscene(*_BARON), "")
            self.session.set_entry("cutsceneNames", number, name.encode("utf-8"))
        return number

    def copy(self, number: int) -> int:
        return self.new(self.scene(number), f"{self.title(number)}, copy")

    def delete(self, number: int) -> None:
        if self.is_original(number):
            raise DataError("The cutscenes of the original game cannot be deleted")
        if uses := self.uses(number):
            raise DataError(f'The event "{uses[0].text}" still plays it. Remove that step first')
        with self.session.step("Delete a cutscene", DataRef(CUTSCENE, number)):
            self.session.set_entry("cutscenes", number, b"")
            self.session.set_entry("cutsceneNames", number, b"")
