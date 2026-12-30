"""The values of a cutscene and of everything in it, for the form in the window."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from ff4workshop.model.cutscene import (
    LONGEST,
    ROOM,
    SCREENS,
    WHOLE,
    Actor,
    Angle,
    Cutscene,
    End,
    Start,
    Turn,
    Way,
)
from ff4workshop.services.cutscenes import editing, room_editing
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.colour_names import colour_choices, kind_choices
from ff4workshop.services.cutscenes.compiling import can_show_vehicles
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, Choice
from ff4workshop.services.cutscenes.effect_sections import effect_sections
from ff4workshop.services.cutscenes.kinds import object_kinds
from ff4workshop.services.cutscenes.map_choice import MapChoice
from ff4workshop.services.cutscenes.motion import camera_at, own_place
from ff4workshop.services.cutscenes.overview import TILE, middle_of, world_size
from ff4workshop.services.cutscenes.zoom import most_zoom
from ff4workshop.services.data.forms import (
    CHECK,
    CHOICE,
    NUMBER,
    TEXT,
    TIME,
    Choices,
    Entry,
    Section,
)

_FAR_AWAY = 9999
_LOOK = "Choose where it looks on the map, or pull the picture."
_FROM_PARTY = (
    "In the game, the camera begins where the party is, and goes the same way from there. "
    "Choose another place on the map to show it here."
)
_PARTY_NOTE = (
    "In the game, the camera stays where the party is. This is only the place that is shown here."
)
_WORLDS = ((0, "Overworld"), (1, "Underground"), (2, "Moon"), (ROOM, "Another map"))
_VIEWS = (
    (int(Angle.AIRSHIP), "From an airship"), (int(Angle.WHALE), "From the Lunar Whale"),
    (int(Angle.ABOVE), "Straight from above"),
)  # fmt: skip
_STARTS = (
    (int(Start.FADE), "Fade out, then go there"), (int(Start.CUT), "Go there at once"),
    (int(Start.HERE), "Begin on the map that is there"),
)  # fmt: skip
_ENDS = (  # The first one is the same as the second on a map with rooms.
    (int(End.BACK), "Back to the map before it"), (int(End.STAY), "Stay on this map"),
    (int(End.DARK), "Dark until the next map"), (int(End.BLACK), "Dark, also on the next map"),
)  # fmt: skip
_END_NOTES = {
    End.STAY: "The party is where the camera ends.",
    End.DARK: "The next step of the event has to go to another place.",
    End.BLACK: "The event has to go to another place, and then fade the screen in.",
}
_TURNS = (
    (int(Turn.AS_IT_MOVES), "Where it goes"), (int(Turn.UP), "Up"), (int(Turn.RIGHT), "Right"),
    (int(Turn.DOWN), "Down"), (int(Turn.LEFT), "Left"),
)  # fmt: skip
_WAYS = (
    (int(Way.STEADY), "At a steady speed"), (int(Way.SOFT), "Starts and stops slowly"),
    (int(Way.WAIT), "Waits, then jumps there"),
)  # fmt: skip


def seconds(time: int) -> str:
    return f"{time / SCREENS:.2f} s"


@dataclass(frozen=True)
class CameraPlace:
    """What the small map of the world shows, and where another place goes."""

    book: CutsceneBook
    scene: Cutscene
    time: int
    put: Callable[[int, int], None]

    @property
    def choice(self) -> MapChoice:
        # The world has no end for the camera: it begins again at the other side.
        x, y = (int(v) % world_size(self.book.pictures, self.scene.world)
                for v in middle_of(self.scene, self.time))  # fmt: skip
        return MapChoice(self.book.events.maps, self.book.pictures, "The camera", self.scene.world,
                         x, y, lambda x, y, _: self.put(x * TILE, y * TILE))  # fmt: skip


class CutsceneSections:
    """The form for what is chosen, at the moment that is shown."""

    def __init__(self, book: CutsceneBook, number: int, choice: Choice, time: int) -> None:
        self._book, self._number = book, number
        self._choice, self._time = choice, time

    @property
    def _scene(self) -> Cutscene:
        return self._book.scene(self._number)

    def all(self) -> list[Section]:
        if self._choice.what == EFFECT:
            return effect_sections(
                self._book, self._scene, self._choice.index, self._time, self._entry, self._put
            )
        return {ACTOR: self._object, CAMERA: self._camera}.get(self._choice.what, self._whole)()

    def _put(self, scene: Cutscene, name: str, merge: object = None) -> None:
        self._book.put(self._number, scene, name, merge and (self._choice, self._time, merge))

    def _entry(
        self, name: str, shape: str, get: Callable[[Cutscene], Any],
        change: Callable[[Cutscene, Any], Cutscene], **more,
    ) -> Entry:  # fmt: skip
        what = {ACTOR: "an object", CAMERA: "the camera", EFFECT: "an effect"}
        step = f"Change {what.get(self._choice.what, 'the cutscene')}"
        return Entry(
            name, shape, lambda: get(self._scene),
            lambda value: self._put(change(self._scene, value), step, name), **more,
        )  # fmt: skip

    def _time_entry(self, name: str, get, change, tip: str = "", least: int = 0) -> Entry:
        return self._entry(name, TIME, get, change, tip=tip, least=least, most=LONGEST)

    # The cutscene itself

    def _whole(self) -> list[Section]:
        book, number = self._book, self._number
        name = Entry(
            "Name", TEXT, lambda: book.title(number), lambda text: book.rename(number, text)
        )

        def simple(name: str, shape: str, key: str, tip: str = "", choices: Choices = ()) -> Entry:
            return self._entry(
                name, shape, lambda s: int(getattr(s, key)),
                lambda s, v: replace(s, **{key: type(getattr(s, key))(v)}),
                tip=tip, choices=choices,
            )  # fmt: skip

        scene = self._scene
        entries = [
            self._time_entry("Length", lambda s: s.length, editing.set_length, least=1),
            self._entry("World", CHOICE, lambda s: s.world, room_editing.set_world,
                        choices=_WORLDS, tip="The map that is below the camera"),
        ]  # fmt: skip
        if scene.is_room:
            entries.append(simple(
                "Map", CHOICE, "room", "The cutscene shows the map where the party is then. "
                "This is the one to show here", book.lists.rooms,
            ))  # fmt: skip
        else:
            entries += [
                self._entry("View", CHOICE, lambda s: int(s.angle),
                            lambda s, v: editing.set_angle(s, Angle(v)), choices=_VIEWS,
                            tip="How the map looks when the camera is far away"),
            ]  # fmt: skip
            if can_show_vehicles(scene):
                entries.append(simple("Parked vehicles", CHECK, "vehicles",
                       "Show the vehicles that the party has left on this map. The preview "
                       "cannot show them, because that depends on the saved game"))  # fmt: skip
        about = ""
        if not book.is_original(number):
            entries.insert(0, name)
        elif book.is_changed(number):
            about = "This cutscene of the original game is changed."
        else:
            about = "This cutscene is as in the original game. You can change everything in it."
        first = Section("Cutscene", tuple(entries), about)
        begin = [] if scene.is_room else [simple(
            "At the start", CHOICE, "start", choices=_STARTS,
            tip="On the map that is there, the camera begins at the party",
        )]  # fmt: skip
        begin.append(self._entry(
            "Battle first", CHOICE, lambda s: -1 if s.battle is None else s.battle,
            lambda s, v: replace(s, battle=None if v < 0 else v),
            choices=book.lists.battles,
            tip="A battle that comes before the cutscene",
        ))  # fmt: skip
        ends = [simple("At the end", CHOICE, "end", choices=_ENDS[scene.is_room :])]
        if not scene.stays_dark:
            ends.append(simple("Play the music of the map again", CHECK, "map_song"))
        note = "" if scene.is_room and scene.end is End.STAY else _END_NOTES.get(scene.end, "")
        return [first, Section("Before and after", (*begin, *ends), note)]

    # Points

    def _point(self) -> Section:
        """When the point at this moment is, or how to make one."""
        scene, choice = self._scene, self._choice
        keys = editing.keys_of(scene, choice)
        at = editing.key_at(scene, choice, self._time)
        if at is None:
            before = editing.key_before(scene, choice, self._time)
            return Section(
                f"At {seconds(self._time)}, after point {before + 1} of {len(keys)}",
                note="Moving it here adds a point at this moment.",
            )
        return Section(f"Point {at + 1} of {len(keys)}, at {seconds(self._time)}")

    def _ways(self, *, camera: bool) -> list[Entry]:
        """How it goes on from the last point. Nothing can come after the last one."""
        scene, choice = self._scene, self._choice
        at, keys = editing.key_before(scene, choice, self._time), editing.keys_of(scene, choice)
        if at + 1 >= len(keys):
            return []
        # The game cannot load a new part of the map all at once.
        may_jump = not camera or keys[at].way is Way.WAIT
        return [self._entry(
            "To the next point", CHOICE, lambda s: int(editing.keys_of(s, choice)[at].way),
            lambda s, v: editing.change_key(s, choice, at, way=Way(v)),
            choices=_WAYS if may_jump else _WAYS[:2],
        )]  # fmt: skip

    # The camera

    def _party(self) -> list[Section]:
        """On a map with rooms, the camera stays where the party is."""

        def place(name: str, key: str) -> Entry:
            return self._entry(
                name, NUMBER, lambda s: getattr(s.camera[0], key) // room_editing.TILE,
                lambda s, v: room_editing.put_party(s, **{key: v * room_editing.TILE}),
                most=room_editing.LAST_TILE, tip="In tiles of the map",
            )  # fmt: skip

        return [Section("Camera", (place("Across", "x"), place("Down", "y")), _PARTY_NOTE)]

    def _camera(self) -> list[Section]:
        if self._scene.is_room:
            return self._party()
        time = self._time

        def put(x: int, y: int) -> None:
            self._put(editing.put_camera(self._scene, time, x, y), "Move the camera")

        def place(name: str, key: str) -> Entry:
            def change(scene: Cutscene, value: int) -> Cutscene:
                view = camera_at(scene, time)
                now = {"x": view.x, "y": view.y, "zoom": view.zoom} | {key: value}
                return editing.put_camera(scene, time, now["x"], now["y"], now["zoom"])

            zooms = key == "zoom"
            most = most_zoom(self._scene.angle) if zooms else _FAR_AWAY
            return self._entry(
                name, NUMBER, lambda s: getattr(camera_at(s, time), key), change,
                least=0 if zooms else -_FAR_AWAY, most=most,
                tip=f"0 is as near as on foot, {most} is the farthest" if zooms
                else "In pixels of the map. A tile has 16",
            )  # fmt: skip

        point = self._point()
        entries = (
            place("Across", "x"), place("Down", "y"), place("Distance", "zoom"),
            *self._ways(camera=True),
        )  # fmt: skip
        return [
            Section("Camera", note=_FROM_PARTY if self._scene.start is Start.HERE else _LOOK,
                    shape="camera map", data=CameraPlace(self._book, self._scene, time, put)),
            Section(point.title, entries, point.note),
        ]  # fmt: skip

    # Objects

    def _object(self) -> list[Section]:
        index, time, zoom = self._choice.index, self._time, self._book.zoom
        actor = self._scene.actors[index]

        def own(name: str, shape: str, key: str, change=None, **more) -> Entry:
            def put(scene: Cutscene, value: Any) -> Cutscene:
                new = replace(scene.actors[index], **{key: value})
                return editing.with_actor(scene, index, new)

            return self._entry(
                name, shape, lambda s: getattr(s.actors[index], key), change or put, **more
            )

        def check(name: str, key: str, tip: str) -> Entry:
            return own(name, CHECK, key, lambda s, v: editing.with_actor(
                s, index, replace(s.actors[index], **{key: bool(v)})), tip=tip)  # fmt: skip

        choices = colour_choices(self._scene, actor.colours)
        first = Section("Object", (
            own("Name", TEXT, "name", tip="For the list below, so that you can tell them apart"),
            own("Looks like", CHOICE, "kind",
                lambda s, v: editing.set_kind(s, index, v),
                choices=kind_choices(self._scene, actor.kind)),
            own("Colours", CHOICE, "colours", choices=choices),
            self._entry("Moves with", CHOICE, lambda s: int(s.actors[index].on_ground),
                        lambda s, v: editing.set_on_ground(zoom, s, index, bool(v)),
                        choices=((0, "The screen"), (1, "The map")),
                        tip="With the map, it stays at its place on the ground when the camera "
                        "moves or goes farther away"),
            *([] if self._scene.is_room and not actor.shadow else [
                own("Shadow", NUMBER, "shadow", most=255, suffix=" px below",
                    tip="How far below it its shadow is. 0 is no shadow")]),
            *self._shadows(actor, check),
            check("Blinks when it appears", "blinks",
                  "It is there more and more often, and all the time after 4 seconds"),
        ))  # fmt: skip
        return [first, self._object_point(index, time), self._object_times(index)]

    @staticmethod
    def _shadows(actor: Actor, check: Callable[[str, str, str], Entry]) -> list[Entry]:
        if not actor.shadow:
            return []
        return [
            check("The shadow stays on the ground", "shadow_stays",
                  "It keeps its place when the object rises or lands"),
            check("Small shadow", "shadow_faint", "As when the camera is near"),
        ]  # fmt: skip

    def _object_point(self, index: int, time: int) -> Section:
        actor = self._scene.actors[index]
        if not actor.start <= time < actor.until:
            return Section("Place", note=f"It is not there at {seconds(time)}.")
        choice, point = self._choice, self._point()

        def place(name: str, part: int) -> Entry:
            def change(scene: Cutscene, value: int) -> Cutscene:
                now = [*own_place(scene.actors[index], time)]
                now[part] = value
                return editing.put_actor(scene, index, time, *now)

            return self._entry(
                name, NUMBER, lambda s: own_place(s.actors[index], time)[part], change,
                least=-_FAR_AWAY, most=_FAR_AWAY,
                tip="In pixels of the map" if actor.on_ground
                else "In pixels from the edge of the screen, which has 256 by 224",
            )  # fmt: skip

        at = editing.key_before(self._scene, choice, time)
        entries = [place("Across", 0), place("Down", 1)]
        if object_kinds()[actor.kind].has_directions:
            entries.append(self._entry(
                "Faces", CHOICE, lambda s: int(s.actors[index].keys[at].turn),
                lambda s, v: editing.change_key(s, choice, at, turn=Turn(v)), choices=_TURNS,
            ))  # fmt: skip
        return Section(point.title, (*entries, *self._ways(camera=False)), point.note)

    def _object_times(self, index: int) -> Section:
        def until(scene: Cutscene) -> int:
            end = scene.actors[index].until
            return scene.length if end == WHOLE else end

        return Section("Time", (
            self._time_entry("Appears", lambda s: s.actors[index].start,
                             lambda s, v: editing.shift_actor(s, index, v),
                             "Everything it does moves along"),
            self._time_entry("Disappears", until,
                             lambda s, v: editing.set_until(s, index, v),
                             "At the end of the cutscene, or earlier"),
        ))  # fmt: skip


def actor_name(scene: Cutscene, index: int) -> str:
    """The name of an object, or what it is, with a number if there are more of them."""
    actor = scene.actors[index]
    if actor.name:
        return actor.name
    name = object_kinds()[actor.kind].name
    same = [i for i, one in enumerate(scene.actors) if one.kind == actor.kind and not one.name]
    return f"{name} {same.index(index) + 1}" if len(same) > 1 else name
