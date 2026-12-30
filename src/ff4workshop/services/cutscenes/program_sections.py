"""The form for the cutscenes of the original game that have no timeline."""

from ff4workshop.services.cutscenes import setting_list as those
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.map_choice import MapChoice
from ff4workshop.services.cutscenes.overview import world_size
from ff4workshop.services.cutscenes.setting_list import place, settings_of
from ff4workshop.services.cutscenes.settings import ANGLE_STEP, Setting
from ff4workshop.services.cutscenes.showing import place_parts
from ff4workshop.services.data.forms import CHOICE, NUMBER, Entry, Section

_CIRCLE, _DEGREES = 512, 360
_WORLDS = ((0, "Overworld"), (1, "Underground"))
_ONE_WORLD = 0xFFFF
_AROUND = "0 is to the right, 90 in front, 180 to the left, and 270 at the back"
_PICTURES = "Its pictures are in the Graphics window, under Text, title and scenes: "
_WALLS = "The walls are on another part of the same map, which layer 2 shows. Edit them on the map."
_SAME = "It does the same every time, so there is nothing to set. "

_ABOUT = {
    those.TENT: "Shows the tent or cabin while the party sleeps. The events below "
    "decide what happens before and after it.",
    those.PROLOGUE: "The words scroll over the picture of Baron. Their text is in the Texts "
    f"window, under Event dialogue. {_PICTURES}Prologue.",
    10: f"Sends the party back to the map where it was before. {_SAME}"
    'The step "Go to another place" leads anywhere.',
    11: f"Sends the party back to the world map where it was before. {_SAME}"
    'The step "Go to another place" leads anywhere.',
    those.SHIP: "Puts the ship in the water near Fabul, so that the party can board it.",
    those.WALLS_1: _WALLS,
    those.WALLS_2: f"{_WALLS} The one before it has to hide layer 1.",
    those.WALLS_3: f"{_WALLS} The first one has to hide layer 1.",
    those.NEAR_BARON: "Parks the Enterprise there, without showing it.",
    29: f"Makes the game forget the last map, so that nothing leads back to it. {_SAME}",
    those.WHALE_TO_GIANT: "The Big Whale flies from the moon to the Giant of Bab-il.",
    those.NEAR_CASTLE: "Parks the Enterprise there, without showing it.",
    those.WHALE_STARTS: "The Big Whale takes off from the place where it is. It stays in the air, "
    f"and the party can fly it. {_SAME}",
    46: f"Takes the Enterprise off the world map. {_SAME}"
    'The cutscene "Put the Enterprise near Baron" brings it back.',
    those.WHALE_FLIES: "The Big Whale flies from the Earth to the moon, or from the moon to the "
    "Earth. The preview shows the way to the moon.",
    those.WHALE_TO_MOON: "The Big Whale flies from the Earth to the moon.",
    those.PROPHECY: "The lines appear one after another. Their text is in the Texts window, under "
    "Event dialogue.",
    those.TELESCOPE: f"It stays until the player presses a button. {_PICTURES}Telescope.",
    those.PLANETS_1: "The planets go around the sun, while the prophecy scrolls through space. "
    f"Its text is in the Texts window, under The prophecy. {_PICTURES}Space.",
    those.PLANETS_2: "One of the moons leaves. The picture of the Earth is made by The planets 1, "
    f"so that has to come before it. {_PICTURES}Space.",
    those.CREDITS: "The names scroll by until The End appears, and then the game stays there. "
    f"Their text is in the Texts window, under The credits. {_PICTURES}Ending.",
    60: f"Goes back to the title screen. {_SAME}",
    those.QUIETER: "Changes the volume of the music that plays.",
    those.LOUDER: "Changes the volume of the music that plays.",
    those.LAST_BATTLE: "Sets the HP of everybody before the final battle.",
}
_PLACED = {
    those.SHIP: "The ship", those.NEAR_BARON: "The Enterprise", those.NEAR_CASTLE: "The Enterprise",
    those.WHALE_TO_GIANT: "The Big Whale", those.WHALE_TO_MOON: "The Big Whale",
}  # fmt: skip
"""What the places are for."""


class ProgramSections:
    def __init__(self, book: CutsceneBook, number: int) -> None:
        self._book, self._number = book, number

    def all(self) -> list[Section]:
        groups: dict[str, list[Setting]] = {}
        for setting in settings_of(self._number):
            groups.setdefault(setting.group, []).append(setting)
        about = Section(self._book.title(self._number), note=_ABOUT[self._number])
        return [about, *(self._section(*group) for group in groups.items())]

    def _section(self, title: str, settings: list[Setting]) -> Section:
        first = settings[0]
        if first.shape == those.PLACE:
            return self._place(title, first)
        entries = tuple(map(self._entry, settings))
        return Section(title, entries, self._shared(settings))

    def _shared(self, settings: list[Setting]) -> str:
        """Which other cutscenes have the same values."""
        others: dict[tuple[str, ...], list[str]] = {}
        for setting in settings:
            names = tuple(self._book.title(n) for n in setting.scenes if n != self._number)
            others.setdefault(names, []).append(f'"{setting.name}"')
        if len(others) == 1:
            return "".join(f"Also changes: {'; '.join(names)}." for names in others if names)
        return "\n".join(
            f"{' and '.join(here)} also changes: {'; '.join(names)}."
            for names, here in others.items() if names
        )  # fmt: skip

    def _entry(self, setting: Setting) -> Entry:
        shape, choices = setting.shape, setting.choices
        if shape == those.ANGLE:
            return self._angle(setting)
        if shape == those.TEXT:
            shape, choices = CHOICE, self._book.lists.scrolls
        elif shape == those.MEMBER:
            shape, choices = CHOICE, self._book.lists.members
        return Entry(
            setting.name, shape, lambda: self._book.settings[setting.key],
            lambda value: self._put(setting, value), choices=choices,
            least=setting.least, most=setting.most, suffix=setting.suffix, step=setting.step,
            tip=setting.tip, original=setting.value,
        )  # fmt: skip

    def _put(self, setting: Setting, value: int) -> None:
        self._book.set(self._number, setting, value)

    def _angle(self, setting: Setting) -> Entry:
        def put(degrees: int) -> None:
            steps = round(degrees * _CIRCLE / _DEGREES / ANGLE_STEP) * ANGLE_STEP
            self._put(setting, steps % _CIRCLE)

        return Entry(
            setting.name, NUMBER,
            lambda: round(self._book.settings[setting.key] * _DEGREES / _CIRCLE), put,
            most=_DEGREES - 1, suffix="\N{DEGREE SIGN}", step=3,
            original=round(setting.value * _DEGREES / _CIRCLE),
            tip=f"{setting.tip}. {_AROUND}".removeprefix(". "),
        )  # fmt: skip

    def _place(self, title: str, setting: Setting) -> Section:
        def now() -> tuple[int, int, int]:
            return place_parts(self._book.settings[setting.key])

        def put(part: int, value: int) -> None:
            parts = [*now()]
            parts[part] = value
            self._put(setting, place(*parts))

        def part(name: str, shape: str, part: int, **more) -> Entry:
            return Entry(name, shape, lambda: now()[part], lambda value: put(part, value),
                         original=place_parts(setting.value)[part], **more)  # fmt: skip

        x, y, world = now()
        last, worlds = world_size(self._book.pictures, world or setting.world) - 1, ()
        tip = "In tiles of the map"
        entries = [
            part("Across", NUMBER, 0, most=last, tip=tip),
            part("Down", NUMBER, 1, most=last, tip=tip),
        ]
        if setting.most > _ONE_WORLD:
            worlds = _WORLDS
            entries.insert(0, part("World", CHOICE, 2, choices=worlds))
        spot = MapChoice(
            self._book.events.maps, self._book.pictures, _PLACED[self._number],
            world or setting.world, x, y,
            lambda x, y, world: self._put(setting, place(x, y, world if worlds else 0)), worlds,
        )  # fmt: skip
        return Section(title, tuple(entries), shape="spot", data=spot)
