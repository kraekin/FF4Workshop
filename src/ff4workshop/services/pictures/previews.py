"""How a picture moves in the game: walking, fighting, and tiles next to each other."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    BATTLER,
    MONSTER_PICTURE,
    MOVING_PICTURE,
    SPRITE_PICTURE,
    SUMMON_PICTURE,
    WEAPON_PICTURE,
)
from ff4workshop.model.maps import Facing
from ff4workshop.model.pictures import FLIP_X, SIDE, Cell, Picture
from ff4workshop.project.session import Session
from ff4workshop.services.pictures.pages import PIECES, Page
from ff4workshop.services.pictures.parts import (
    CASTING,
    WALKERS,
    Part,
    parts_of,
    picture_of,
)

_WALK_TIME, _POSE_TIME, _TILE_TIME = 16, 8, 8
"""Frames of the console for each picture."""
_MIRROR = 0x40
_ACROSS = 3
"""Tiles are shown three times next to each other and below each other."""
_ONE_WAY = ((16,), (16, 17), (16, 17, 18, 19), (16, 20))
"""The entries of npcFrames for characters that have only one direction."""
_FOUR_STEPS, _TWO_STEPS = 0x30, 0x46
_BATTLE = (MONSTER_PICTURE, SUMMON_PICTURE, BATTLER, WEAPON_PICTURE, ATTACK_PICTURE)
_FIGHTS = (
    ("Running", ("Standing", "Running")),
    ("Attack with the right arm", ("Right arm up", "Right arm up", "Running", "Running")),
    ("Attack with the left arm",
     ("Left arm up", "Left arm up", "Left arm down", "Left arm down")),
    ("Cheering", ("Standing", "Cheering")),
    (CASTING, (CASTING, f"{CASTING}, second")),
)  # fmt: skip
"""The poses that take turns, from CharAnimPoseTbl."""


@dataclass(frozen=True)
class Frame:
    picture: Picture
    down: int = 0
    """Pixels that it sits lower. People bob while they walk."""


@dataclass(frozen=True)
class Motion:
    name: str
    frames: tuple[Frame, ...]
    time: int = 0
    """Frames of the console, 60 each second, for each picture."""
    whole: bool = False
    """Something large, to be shown as a whole."""


@dataclass(frozen=True)
class Preview:
    motions: tuple[Motion, ...]
    in_battle: bool = False
    """Whether it belongs in front of a battle background."""


def preview_of(session: Session, page: Page, view: int, chosen: Part | None) -> Preview:
    """How the game shows a page. Chosen is the part of the view that is worked on."""
    kind = page.ref.kind
    if view and page.views[view].name == PIECES:
        return _from_pieces(session, page)
    picture, parts = page.views[view].picture, parts_of(page, view)
    still = picture_of(picture, chosen) if chosen else picture
    if kind == MOVING_PICTURE and parts and chosen:
        first = parts.parts.index(chosen) // 4 * 4
        steps = [_repeated(picture_of(picture, p)) for p in parts.parts[first : first + 4]]
        return Preview((Motion("Moving", tuple(map(Frame, steps)), _TILE_TIME),))
    motions = [Motion("As it is", (Frame(still),), whole=chosen is None)]
    if kind == SPRITE_PICTURE:
        motions = _walks(session, page.ref.index, picture) + motions
    elif kind == BATTLER and parts:
        by_name = {part.name: part for part in parts.parts}
        motions += [
            Motion(
                name,
                tuple(Frame(picture_of(picture, by_name[pose])) for pose in poses),
                _POSE_TIME,
            )
            for name, poses in _FIGHTS if set(poses) <= by_name.keys()
        ]  # fmt: skip
    return Preview(tuple(motions), kind in _BATTLE)


def _from_pieces(session: Session, page: Page) -> Preview:
    """While someone draws on loose pieces, show what the game makes of them."""
    if page.ref.kind == BATTLER:
        return preview_of(session, page, 0, None)
    motions = [
        Motion(view.name, (Frame(view.picture),), whole=True)
        for view in page.views if view.name != PIECES
    ]  # fmt: skip
    return Preview(tuple(motions), page.ref.kind in _BATTLE)


def _repeated(picture: Picture) -> Picture:
    """The same thing again on all sides, to see whether its edges fit."""
    columns = picture.columns
    rows = [picture.cells[i : i + columns] for i in range(0, len(picture.cells), columns)]
    cells = tuple(cell for _ in range(_ACROSS) for row in rows for cell in row * _ACROSS)
    return Picture(picture.form, columns * _ACROSS, cells, picture.row_size, picture.solid)


def _walks(session: Session, sprite: int, picture: Picture) -> list[Motion]:
    if sprite < WALKERS:
        found = [
            (f"Walking {facing.label.lower()}", (facing.value * 2, facing.value * 2 + 1))
            for facing in (Facing.DOWN, Facing.UP, Facing.LEFT, Facing.RIGHT)
        ]
    else:
        kind = 2 if sprite < _FOUR_STEPS else 1 if sprite < _TWO_STEPS else 3
        found = [("Moving", _ONE_WAY[kind])]
    motions = []
    for name, entries in found:
        frames = [_sprite(session.entries("npcFrames")[i], picture) for i in entries]
        if all(frames):
            motions.append(Motion(name, tuple(frames), _WALK_TIME))
    return motions


def _sprite(entry: bytes, picture: Picture) -> Frame | None:
    """Put four pieces together as the game does. None if the character has fewer."""
    pieces = _in_order(picture)
    cells: list[Cell | None] = [None] * 4
    for i in range(0, 16, 4):
        x, y, number, flags = entry[i : i + 4]
        if number >= len(pieces):
            return None
        flip = FLIP_X if flags & _MIRROR else 0
        cells[y // SIDE * 2 + x // SIDE] = pieces[number]._replace(flip=flip)
    return Frame(Picture(picture.form, 2, tuple(cells), picture.row_size), entry[1] % SIDE)


def _in_order(picture: Picture) -> Sequence[Cell]:
    return sorted(_cells(picture), key=lambda cell: cell.at)


def _cells(picture: Picture) -> Iterable[Cell]:
    return (cell for cell in picture.cells if cell)
