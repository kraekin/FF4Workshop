"""Splitting a page into the things on it: the poses of a character, or the tiles of a map."""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from itertools import count

from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    BATTLER,
    MOVING_PICTURE,
    SPRITE_PICTURE,
    SUMMON_PICTURE,
    TILE_PICTURE,
    VEHICLE_PICTURE,
    WEAPON_PICTURE,
    WORLD_PICTURE,
)
from ff4workshop.model.pictures import Picture
from ff4workshop.services.pictures.effect_pages import SHEET
from ff4workshop.services.pictures.pages import PIECES, Page
from ff4workshop.services.pictures.shapes import Box

_BLOCK = 4
"""Pieces."""
_STEPS = 4
"""The pictures of a moving tile."""
WALKS = (
    "Down", "Up", "Left", "Left, a step", "Looks down", "Raises a hand", "Hand up high",
    "Lies on the ground",
)  # fmt: skip
"""Many have only the first four. Events show the others."""
_TWO_COLUMN = (
    "Standing", "Ready", "Running", "On the knees", "Right arm up", "Left arm down",
    "Left arm up", "Hit", "Cheering",
)  # fmt: skip
FALLEN, CASTING, CASTING_2, SPECIAL = "Fallen", "Casting", "Casting, second", "Special"
_LAST_ROW = (
    (FALLEN, (4, 4, 3, 2)), (CASTING, (7, 3, 2, 3)), (CASTING_2, (9, 3, 2, 3)),
    (SPECIAL, (11, 3, 3, 3)),
)  # fmt: skip
"""The poses that are not two pieces wide, or not where the others are."""
_SMALL_SHEET = tuple((f"Pose {i + 1}", (i * 2, 0, 2, 3)) for i in range(5)) + (
    ("Pose 6", (10, 0, 3, 3)),
)
_FULL_SHEET = 6


@dataclass(frozen=True)
class Part:
    name: str
    columns: int
    cells: tuple[int, ...]
    """Which cells of the whole picture it has, row by row."""
    box: Box
    """Where it is in the whole picture, in cells."""


@dataclass(frozen=True)
class Parts:
    word: str
    """What they are called."""
    parts: tuple[Part, ...]

    @cached_property
    def by_cell(self) -> dict[int, int]:
        """The part that each cell belongs to."""
        return {cell: i for i, part in enumerate(self.parts) for cell in part.cells}


def _part(picture: Picture, name: str, box: Box) -> Part:
    x, y, width, height = box
    cells = [
        row * picture.columns + column
        for row in range(y, y + height) for column in range(x, x + width)
    ]  # fmt: skip
    return Part(name, width, tuple(cells), box)


def _has_graphics(picture: Picture, part: Part) -> bool:
    return any(i < len(picture.cells) and picture.cells[i] for i in part.cells)


def _grid(picture: Picture, side: int, names: Iterable[str]) -> tuple[Part, ...]:
    """Blocks of the same size. Those without graphics are left out."""
    found, given = [], iter(names)
    for y in range(0, picture.rows, side):
        for x in range(0, picture.columns, side):
            name = next(given)
            part = _part(picture, name, (x, y, side, side))
            if _has_graphics(picture, part):
                found.append(part)
    return tuple(found)


def _count(word: str, first: int = 0) -> Iterable[str]:
    number = first
    while True:
        yield f"{word} {number}"
        number += 1


def _walks(directions: bool) -> Iterable[str]:
    yield from WALKS if directions else ()
    yield from _count("Pose", len(WALKS) + 1 if directions else 1)


def parts_of(page: Page, view: int) -> Parts | None:
    """None for a picture that is one thing, like a monster."""
    if not page.views:
        return None
    shown, kind = page.views[view], page.ref.kind
    picture = shown.picture
    if shown.name == PIECES:
        return Parts(
            "Pieces",
            _grid(picture, 1, (f"Piece {shown.piece_at(i)}" for i in count())),
        )
    if kind in (TILE_PICTURE, WORLD_PICTURE):
        return Parts("Tiles", _grid(picture, 2, _count("Tile")))
    if kind == SPRITE_PICTURE and len(picture.cells) > 4:
        return Parts("Poses", _grid(picture, 2, _walks(page.walks)))
    if kind == WEAPON_PICTURE and page.ref.index != SHEET:
        if len(picture.cells) <= _BLOCK:
            return None
        return Parts("Pictures", _grid(picture, 2, _count("Picture", 1)))
    if kind in (VEHICLE_PICTURE, WEAPON_PICTURE, ATTACK_PICTURE):
        return Parts("Blocks", _grid(picture, 2, _count("Block", 1)))
    if kind == BATTLER:
        if picture.rows < _FULL_SHEET:
            boxes = _SMALL_SHEET
        else:
            boxes = (
                tuple((name, (i % 7 * 2, i // 7 * 3, 2, 3)) for i, name in enumerate(_TWO_COLUMN))
                + _LAST_ROW
            )
        poses = (_part(picture, *box) for box in boxes)
        return Parts("Poses", tuple(pose for pose in poses if _has_graphics(picture, pose)))
    if kind == SUMMON_PICTURE and page.poses > 1:
        width = picture.columns // page.poses
        boxes = [(f"Pose {i + 1}", (i * width, 0, width, picture.rows)) for i in range(page.poses)]
        return Parts("Poses", tuple(_part(picture, *box) for box in boxes))
    if kind == MOVING_PICTURE:
        return Parts("Pictures", tuple(_moving(picture)))
    return None


def _moving(picture: Picture) -> Iterable[Part]:
    """Four pieces in a row are one tile, and the next four are its next picture."""
    for i in range(0, len(picture.cells), 4):
        tile, step = divmod(i // 4, _STEPS)
        box = (step * 4, tile, 4, 1)
        yield Part(f"Tile {tile + 1}, picture {step + 1}", 2, tuple(range(i, i + 4)), box)


def picture_of(picture: Picture, part: Part) -> Picture:
    """A part as a picture of its own."""
    cells = tuple(picture.cells[i] if i < len(picture.cells) else None for i in part.cells)
    return Picture(picture.form, part.columns, cells, picture.row_size, picture.solid)
