"""The values of a cutscene and of everything in it, for the form in the window."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from ff4workshop.model.cutscene import LONGEST, SCREENS, WHOLE, Cutscene, Kind, Turn, Way
from ff4workshop.model.scripts import SILENCE, SONGS, SOUNDS
from ff4workshop.services.cutscenes import editing
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, Choice
from ff4workshop.services.cutscenes.kinds import (
    EXPLOSION,
    GIANT,
    GROUND_EXPLOSION,
    SEA,
    VEHICLES_1,
    VEHICLES_2,
    VEHICLES_3,
    VEHICLES_4,
    WHIRLPOOL,
    object_kinds,
)
from ff4workshop.services.cutscenes.motion import camera_at, own_place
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
from ff4workshop.services.sound.names import sound_name
from ff4workshop.services.sound.tune import song_piece, sound_piece

_FAR_AWAY = 9999
_WORLDS = ((0, "Overworld"), (1, "Underground"), (2, "Moon"))
_VIEWS = ((0, "From an airship"), (1, "From the Lunar Whale"))
_ENDS = ((0, "Back to the map"), (1, "It stays dark"))
_SETS = (
    (VEHICLES_1, "Enterprise, ship, hovercraft"), (VEHICLES_2, "Black Chocobo"),
    (VEHICLES_3, "Red Wings, Falcon"), (VEHICLES_4, "Lunar Whale"), (EXPLOSION, "Fire"),
    (GROUND_EXPLOSION, "Fire, second set"), (WHIRLPOOL, "Whirlpool"), (SEA, "Water, Leviathan"),
    (GIANT, "Giant of Bab-il"), (1, "Tent"), (2, "Cabin"),
)  # fmt: skip
_TURNS = (
    (int(Turn.AS_IT_MOVES), "Where it goes"), (int(Turn.UP), "Up"), (int(Turn.RIGHT), "Right"),
    (int(Turn.DOWN), "Down"), (int(Turn.LEFT), "Left"),
)  # fmt: skip
_WAYS = (
    (int(Way.STEADY), "At a steady speed"), (int(Way.SOFT), "Starts and stops slowly"),
    (int(Way.WAIT), "Waits, then jumps there"),
)  # fmt: skip
_SPREADS = ((0, "Very wide"), (1, "Wide"), (2, "Narrow"), (3, "Very narrow"))
_LOOKS = ((0, "In the air"), (1, "On the ground"))
EFFECT_NAMES = {
    Kind.FADE_IN: "Fade in", Kind.FADE_OUT: "Fade out", Kind.SHAKE: "Shake the screen",
    Kind.FLASH: "Flash", Kind.EXPLOSIONS: "Explosions", Kind.SOUND: "Play a sound",
    Kind.SONG: "Play music", Kind.FADE_SONG: "Fade out the music",
}  # fmt: skip


def seconds(time: int) -> str:
    return f"{time / SCREENS:.2f} s"


@dataclass(frozen=True)
class CameraPlace:
    """What the small map of the world shows, and what a click on it does."""

    book: CutsceneBook
    scene: Cutscene
    time: int
    put: Callable[[int, int], None]


class CutsceneSections:
    """The form for what is chosen, at the moment that is shown."""

    def __init__(self, book: CutsceneBook, number: int, choice: Choice, time: int) -> None:
        self._book, self._number = book, number
        self._choice, self._time = choice, time

    @property
    def _scene(self) -> Cutscene:
        return self._book.scene(self._number)

    def all(self) -> list[Section]:
        return {ACTOR: self._object, CAMERA: self._camera, EFFECT: self._effect}.get(
            self._choice.what, self._whole
        )()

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
                lambda s, v: replace(s, **{key: v if key == "world" else bool(v)}),
                tip=tip, choices=choices,
            )  # fmt: skip

        first = Section("Cutscene", (
            name,
            self._time_entry("Length", lambda s: s.length, editing.set_length, least=1),
            simple("World", CHOICE, "world", "The map that is below the camera", _WORLDS),
            self._entry("View", CHOICE, lambda s: int(s.far),
                        lambda s, v: editing.set_far(s, bool(v)), choices=_VIEWS,
                        tip="How the map looks when the camera is far away"),
            simple("Parked vehicles", CHECK, "vehicles",
                   "Show the vehicles that the party has left on this map. The preview cannot "
                   "show them, because that depends on the saved game"),
        ))  # fmt: skip
        dark = self._scene.stays_dark
        end = [simple("At the end", CHOICE, "stays_dark", choices=_ENDS)]
        if not dark:
            end.append(simple("Play the music of the map again", CHECK, "map_song"))
        note = "The next step of the event has to go to another place." if dark else ""
        return [first, Section("Afterwards", tuple(end), note)]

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
        at = editing.key_before(scene, choice, self._time)
        if at + 1 >= len(editing.keys_of(scene, choice)):
            return []
        return [self._entry(
            "To the next point", CHOICE, lambda s: int(editing.keys_of(s, choice)[at].way),
            lambda s, v: editing.change_key(s, choice, at, way=Way(v)),
            # The game cannot load a new part of the map all at once.
            choices=_WAYS[:2] if camera else _WAYS,
        )]  # fmt: skip

    # The camera

    def _camera(self) -> list[Section]:
        time = self._time

        def put(x: int, y: int) -> None:
            self._put(editing.put_camera(self._scene, time, x, y), "Move the camera", "map")

        def place(name: str, key: str) -> Entry:
            def change(scene: Cutscene, value: int) -> Cutscene:
                view = camera_at(scene, time)
                now = {"x": view.x, "y": view.y, "zoom": view.zoom} | {key: value}
                return editing.put_camera(scene, time, now["x"], now["y"], now["zoom"])

            zooms = key == "zoom"
            most = most_zoom(self._scene.far) if zooms else _FAR_AWAY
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
            Section("Camera", note="Click the map to look there, or pull the picture.",
                    shape="camera map", data=CameraPlace(self._book, self._scene, time, put)),
            Section(point.title, entries, point.note),
        ]  # fmt: skip

    # Objects

    def _object(self) -> list[Section]:
        index, time, zoom = self._choice.index, self._time, self._book.zoom
        actor, kinds = self._scene.actors[index], object_kinds()

        def own(name: str, shape: str, key: str, change=None, **more) -> Entry:
            def put(scene: Cutscene, value: Any) -> Cutscene:
                new = replace(scene.actors[index], **{key: value})
                return editing.with_actor(scene, index, new)

            return self._entry(
                name, shape, lambda s: getattr(s.actors[index], key), change or put, **more
            )

        choices = _SETS
        if actor.colours not in dict(_SETS):
            choices = (*_SETS, (actor.colours, f"Colours {actor.colours}"))
        first = Section("Object", (
            own("Name", TEXT, "name", tip="For the list below, so that you can tell them apart"),
            own("Looks like", CHOICE, "kind",
                lambda s, v: editing.set_kind(s, index, v),
                choices=tuple((kind.number, kind.name) for kind in kinds.values())),
            own("Colours", CHOICE, "colours", choices=choices),
            self._entry("Moves with", CHOICE, lambda s: int(s.actors[index].on_ground),
                        lambda s, v: editing.set_on_ground(zoom, s, index, bool(v)),
                        choices=((0, "The screen"), (1, "The map")),
                        tip="With the map, it stays at its place on the ground when the camera "
                        "moves or goes farther away"),
            own("Shadow", NUMBER, "shadow", most=100, suffix=" px below",
                tip="How far below it its shadow is. 0 is no shadow"),
        ))  # fmt: skip
        return [first, self._object_point(index, time), self._object_times(index)]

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

    # Effects

    def _effect(self) -> list[Section]:
        index = self._choice.index
        kind = self._scene.effects[index].kind
        entries = [self._time_entry(
            "Starts", lambda s: s.effects[index].start,
            lambda s, v: editing.move_effect(s, index, v),
        )]  # fmt: skip
        if kind not in editing.MOMENTS:
            entries.append(self._time_entry(
                "Takes", lambda s: s.effects[index].length,
                lambda s, v: editing.resize_effect(s, index, s.effects[index].start + v),
            ))  # fmt: skip
        notes = {
            Kind.FLASH: "It flashes again and again until the time is over. With 0 it is once.",
            Kind.FADE_SONG: "The music is gone after about 2.6 seconds.",
            Kind.EXPLOSIONS: "The game chooses the places at random within the box, so they are "
            "different each time.",
        }
        entries += self._values(index, kind)
        return [Section(EFFECT_NAMES[kind], tuple(entries), notes.get(kind, ""))]

    def _values(self, index: int, kind: Kind) -> list[Entry]:
        session, labels = self._book.session, self._book.events.labels

        def value(name: str, shape: str, place: int, **more) -> Entry:
            return self._entry(
                name, shape, lambda s: s.effects[index].values[place],
                lambda s, v: editing.set_value(s, index, place, v), **more,
            )  # fmt: skip

        if kind is Kind.SOUND:
            names = tuple(
                (n, "0, stops a sound" if n == SILENCE else sound_name(labels, n))
                for n in range(SOUNDS)
            )
            return [value("Sound", CHOICE, 0, choices=names,
                          listen=lambda number: sound_piece(session, number))]  # fmt: skip
        if kind is Kind.SONG:
            names = tuple((n, labels.song(n)) for n in range(SONGS))
            return [value("Music", CHOICE, 0, choices=names,
                          listen=lambda number: song_piece(session, number))]  # fmt: skip
        if kind is not Kind.EXPLOSIONS:
            return []
        ring = self._scene.effects[index].values[6]
        spread = [] if ring else [
            value("Spread across", CHOICE, 3, choices=_SPREADS),
            value("Spread down", CHOICE, 4, choices=_SPREADS),
        ]  # fmt: skip
        return [
            value("Across", NUMBER, 0, most=255, tip="The middle, in pixels of the screen"),
            value("Down", NUMBER, 1, most=223, tip="The middle, in pixels of the screen"),
            value("At once", NUMBER, 2, least=1, most=8),
            value("In a ring", CHECK, 6),
            *spread,
            value("Colours", CHOICE, 5, choices=_LOOKS),
        ]


def actor_name(scene: Cutscene, index: int) -> str:
    """The name of an object, or what it is, with a number if there are more of them."""
    actor = scene.actors[index]
    if actor.name:
        return actor.name
    name = object_kinds()[actor.kind].name
    same = [i for i, one in enumerate(scene.actors) if one.kind == actor.kind and not one.name]
    return f"{name} {same.index(index) + 1}" if len(same) > 1 else name
