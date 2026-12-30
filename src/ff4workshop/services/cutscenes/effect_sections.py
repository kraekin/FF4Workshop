"""The values of the effects of a cutscene, for the form in the window."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from ff4workshop.model.cutscene import (
    BLUE,
    GREEN,
    KNOT,
    PARKED,
    RED,
    SPIRAL,
    STRONGEST,
    Cutscene,
    Effect,
    Kind,
)
from ff4workshop.model.scripts import SILENCE, SONGS, SOUNDS
from ff4workshop.services.cutscenes import editing, effect_places
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.services.cutscenes.colour_names import colour_choices, kind_choices
from ff4workshop.services.cutscenes.kinds import object_kinds
from ff4workshop.services.cutscenes.lights import FARTHEST, MOST_LIGHTS
from ff4workshop.services.cutscenes.map_choice import MapChoice
from ff4workshop.services.cutscenes.map_tiles import MapTiles
from ff4workshop.services.data.forms import CHECK, CHOICE, NUMBER, TIME, Entry, Section
from ff4workshop.services.sound.names import sound_name
from ff4workshop.services.sound.tune import song_piece, sound_piece

_SPREADS = ((0, "Very wide"), (1, "Wide"), (2, "Narrow"), (3, "Very narrow"))
_LOOKS = ((0, "In the air"), (1, "On the ground"))
_TINTS = (
    (BLUE | GREEN, "Red"), (BLUE | RED, "Green"), (GREEN | RED, "Blue"), (BLUE, "Yellow"),
    (GREEN, "Purple"), (RED, "Turquoise"), (BLUE | GREEN | RED, "Black"),
)  # fmt: skip
_QUAKES = ((0, "Wildly"), (1, "Less and less"))
_PATHS = ((SPIRAL, "A spiral"), (KNOT, "Loops, with a tail of fire"))
_VOLUMES = ((0, "Down, to half"), (1, "Back up"))
_FAR_LAYER = 1023
_WORLDS = ((0, "Overworld"), (1, "Underground"), (2, "Moon"))
EFFECT_NAMES = {
    Kind.FADE_IN: "Fade in", Kind.FADE_OUT: "Fade out", Kind.FLASH: "Flash",
    Kind.TINT: "Colour the map",
    Kind.SHAKE: "Shake the screen", Kind.QUAKE: "Jolt the map",
    Kind.EXPLOSIONS: "Explosions", Kind.LIGHTS: "Circling objects",
    Kind.SOUND: "Play a sound", Kind.SONG: "Play music", Kind.FADE_SONG: "Fade out the music",
    Kind.VOLUME: "Turn the music down or up",
    Kind.TILES: "Change map tiles", Kind.LAYER: "Move map layer 2", Kind.PARK: "Park a vehicle",
    Kind.SWITCH: "Story switch", Kind.BUTTON: "Wait for a button",
}  # fmt: skip
_NOTES = {
    Kind.FLASH: "It flashes again and again until the time is over. With 0 it is once.",
    Kind.FADE_SONG: "The music is gone after about 2.6 seconds.",
    Kind.EXPLOSIONS: "The game chooses the places at random within the box, so they are "
    "different each time.",
    Kind.TINT: "The colour stays until another effect of this kind, also after the cutscene if "
    "the party stays on the map. Objects keep theirs.",
    Kind.PARK: "The party finds it there after the cutscene. The picture does not show it.",
    Kind.VOLUME: "It takes about a second. New music begins at its full volume.",
    Kind.LAYER: "The layer stays there, also after the cutscene, until the map is loaded again.",
    Kind.BUTTON: "The game waits here until the player presses a button. The preview goes on.",
    Kind.SWITCH: "This stays after the cutscene, as if a step of an event had done it.",
}
_TILE_NOTE = (
    "Click a tile to put it there, or drag over several. This is how the map looks until it is "
    "loaded again."
)
_FAR_AWAY = 4095


@dataclass(frozen=True)
class TileChoice:
    """What the tiles of the map show in the form, and what a click on them does."""

    tiles: MapTiles
    put: Callable[[int, int, bytes], None]


def effect_sections(
    book: CutsceneBook, scene: Cutscene, index: int, time: int, entry: Callable[..., Entry],
    put: Callable[[Cutscene, str], None],
) -> list[Section]:  # fmt: skip
    return _Sections(book, scene, index, time, entry, put).all()


class _Sections:
    def __init__(self, book, scene, index, time, entry, put) -> None:
        self._book, self._scene, self._index, self._time = book, scene, index, time
        self._entry, self._put = entry, put
        self._kind = scene.effects[index].kind

    @property
    def _effect(self) -> Effect:
        return self._scene.effects[self._index]

    def _value(self, name: str, shape: str, place: int, **more) -> Entry:
        index = self._index
        return self._entry(
            name, shape, lambda s: s.effects[index].values[place],
            lambda s, v: editing.set_value(s, index, place, v), **more,
        )  # fmt: skip

    def _own(self, name: str, shape: str, get: Callable[[Effect], Any], change, **more) -> Entry:
        """A value that is not simply one of the numbers."""
        index = self._index
        return self._entry(
            name, shape, lambda s: get(s.effects[index]),
            lambda s, v: editing.with_effect(s, index, change(s.effects[index], v)), **more,
        )  # fmt: skip

    def all(self) -> list[Section]:
        index, kind = self._index, self._kind
        entries = [self._entry(
            "Starts", TIME, lambda s: s.effects[index].start,
            lambda s, v: editing.move_effect(s, index, v), most=self._scene.length - 1,
        )]  # fmt: skip
        if kind not in editing.MOMENTS:
            entries.append(self._entry(
                "Takes", TIME, lambda s: s.effects[index].length,
                lambda s, v: editing.resize_effect(s, index, s.effects[index].start + v),
                most=self._scene.length,
            ))  # fmt: skip
        make = {
            Kind.SOUND: self._sound, Kind.SONG: self._song, Kind.EXPLOSIONS: self._explosions,
            Kind.TINT: self._tint, Kind.LIGHTS: self._lights, Kind.TILES: self._tiles,
            Kind.PARK: self._park, Kind.SWITCH: self._switch, Kind.QUAKE: self._quake,
            Kind.VOLUME: self._volume, Kind.LAYER: self._layer,
        }.get(kind)  # fmt: skip
        entries += make() if make else []
        first = Section(EFFECT_NAMES[kind], tuple(entries), _NOTES.get(kind, ""))
        if kind is Kind.EXPLOSIONS:
            return [first, *self._more_places()]
        if kind is Kind.TILES:
            return [first, self._choose_tiles()]
        if kind is Kind.PARK:
            return [first, self._choose_place()]
        return [first]

    # Each kind

    def _sound(self) -> list[Entry]:
        session, labels = self._book.session, self._book.events.labels
        names = tuple(
            (n, "0, stops a sound" if n == SILENCE else sound_name(labels, n))
            for n in range(SOUNDS)
        )
        return [self._value("Sound", CHOICE, 0, choices=names,
                            listen=lambda number: sound_piece(session, number))]  # fmt: skip

    def _song(self) -> list[Entry]:
        session, labels = self._book.session, self._book.events.labels
        names = tuple((n, labels.song(n)) for n in range(SONGS))
        return [self._value("Music", CHOICE, 0, choices=names,
                            listen=lambda number: song_piece(session, number))]  # fmt: skip

    def _explosions(self) -> list[Entry]:
        zoom, index, time = self._book.zoom, self._index, self._time
        effect = self._effect
        ring, on_map = effect_places.is_ring(effect), effect_places.on_map(effect)
        return [
            *self._place(0, on_map),
            *([] if ring else self._spread(3)),
            self._value("At once", NUMBER, 2, least=1, most=8),
            self._own("In a ring", CHECK, lambda e: int(effect_places.is_ring(e)),
                      lambda e, v: effect_places.set_ring(e, bool(v))),
            self._entry(
                "Moves with", CHOICE, lambda s: int(effect_places.on_map(s.effects[index])),
                lambda s, v: effect_places.set_on_map(zoom, s, index, time, bool(v)),
                choices=((0, "The screen"), (1, "The map")),
                tip="With the map, they stay at their place on the ground when the camera moves",
            ),
            self._value("Colours", CHOICE, 5, choices=_LOOKS),
            self._own("Places", NUMBER, effect_places.count, effect_places.set_count,
                      least=1, most=effect_places.MOST_PLACES,
                      tip="With several places, the explosions go from one to the next"),
        ]  # fmt: skip

    def _place(self, first: int, on_map: bool) -> list[Entry]:
        tip = "The middle, in pixels of the map" if on_map else (
            "The middle, in pixels of the screen"
        )  # fmt: skip
        return [
            self._value("Across", NUMBER, first, most=_FAR_AWAY if on_map else 255, tip=tip),
            self._value("Down", NUMBER, first + 1, most=_FAR_AWAY if on_map else 223, tip=tip),
        ]

    def _spread(self, first: int) -> list[Entry]:
        return [
            self._value("Spread across", CHOICE, first, choices=_SPREADS),
            self._value("Spread down", CHOICE, first + 1, choices=_SPREADS),
        ]

    def _more_places(self) -> list[Section]:
        effect = self._effect
        on_map, ring = effect_places.on_map(effect), effect_places.is_ring(effect)
        return [
            Section(f"Place {number + 1}", (
                *self._place(first, on_map), *([] if ring else self._spread(first + 2)),
            ))
            for number, first in enumerate(range(7, len(effect.values), 4), 1)
        ]  # fmt: skip

    def _tint(self) -> list[Entry]:
        return [
            self._value("Colour", CHOICE, 0, choices=_TINTS),
            self._value("At the start", NUMBER, 1, most=STRONGEST, tip="0 is as usual"),
            self._value("At the end", NUMBER, 2, most=STRONGEST, tip="0 is as usual"),
            self._own(
                "Comes and goes", TIME, lambda e: e.values[3],
                lambda e, v: replace(e, values=(*e.values[:3], v)), most=0xFF,
                tip="How long it takes to get strong and weak once. With 0 it changes only once",
            ),
        ]  # fmt: skip

    def _lights(self) -> list[Entry]:
        kinds = object_kinds()
        effect = self._effect
        knot = effect.values[0] == KNOT
        return [
            self._value("Fly in", CHOICE, 0, choices=_PATHS),
            *self._place(1, False),
            self._own(
                "Looks like", CHOICE, lambda e: e.values[3],
                lambda e, v: replace(e, values=(*e.values[:3], v, kinds[v].colours, *e.values[5:])),
                choices=kind_choices(self._scene, effect.values[3]),
            ),
            self._value("Colours", CHOICE, 4,
                        choices=colour_choices(self._scene, effect.values[4])),
            self._value("How many", NUMBER, 5, least=1, most=MOST_LIGHTS),
            self._value("Size at the start", NUMBER, 6, most=FARTHEST,
                        tip="How far from the middle, in pixels"),
            self._value("Size at the end", NUMBER, 7, most=FARTHEST,
                        tip="How far from the middle, in pixels"),
            self._value("Begins at" if knot else "Turns", NUMBER, 8, most=255,
                        tip="Where in the loops they begin. 256 would be a full turn" if knot
                        else "How fast they turn while the circle gets larger or smaller"),
        ]  # fmt: skip

    def _tiles(self) -> list[Entry]:
        last = self._book.pictures.map_tiles(self._scene).last
        return [
            self._value("Across", NUMBER, 0, most=last, tip="In tiles of the map"),
            self._value("Down", NUMBER, 1, most=last, tip="In tiles of the map"),
        ]

    def _choose_tiles(self) -> Section:
        def put(across: int, down: int, tiles: bytes) -> None:
            pieces = found.pieces(across, down, tiles)
            effect = self._effect
            values = (*effect.values[:2], across, down, *pieces)
            new = replace(effect, values=values)
            self._put(editing.with_effect(self._scene, self._index, new), "Change map tiles")

        found = self._book.pictures.map_tiles(self._scene)
        return Section("New tiles", note=_TILE_NOTE, shape="tiles", data=TileChoice(found, put))

    def _park(self) -> list[Entry]:
        return [
            self._value("Vehicle", CHOICE, 0, choices=tuple(enumerate(PARKED))),
            self._value("It is there", CHECK, 1, tip="Without this, it is gone"),
            self._value("World", CHOICE, 4, choices=_WORLDS),
            self._value("Across", NUMBER, 2, tip="In tiles of the world map"),
            self._value("Down", NUMBER, 3, tip="In tiles of the world map"),
            self._value("The party gets out of its vehicle", CHECK, 5),
        ]

    def _choose_place(self) -> Section:
        def put(x: int, y: int, world: int) -> None:
            effect = self._effect
            new = replace(effect, values=(*effect.values[:2], x, y, world, *effect.values[5:]))
            self._put(editing.with_effect(self._scene, self._index, new), "Park a vehicle")

        vehicle, _, x, y, world = self._effect.values[:5]
        choice = MapChoice(self._book.events.maps, self._book.pictures, PARKED[vehicle],
                           world, x, y, put, _WORLDS)  # fmt: skip
        return Section("Its place on the map", shape="spot", data=choice)

    def _switch(self) -> list[Entry]:
        return [
            self._value("Switch", CHOICE, 0, choices=self._book.lists.switches),
            self._value("Turn it", CHOICE, 1, choices=((1, "On"), (0, "Off"))),
        ]

    def _quake(self) -> list[Entry]:
        return [self._value("It jumps", CHOICE, 0, choices=_QUAKES,
                            tip="Less and less is as after a heavy step")]  # fmt: skip

    def _volume(self) -> list[Entry]:
        return [self._value("Turn it", CHOICE, 0, choices=_VOLUMES)]

    def _layer(self) -> list[Entry]:
        def place(name: str, at: int) -> Entry:
            return self._value(
                name, NUMBER, at, least=-_FAR_LAYER, most=_FAR_LAYER,
                tip="In pixels. 0 is where it is on the map",
            )  # fmt: skip

        return [
            place("Right, at the start", 0),
            place("Down, at the start", 1),
            place("Right, at the end", 2),
            place("Down, at the end", 3),
            self._value("Hide layer 1", CHECK, 4),
        ]
