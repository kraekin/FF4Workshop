"""How the game puts called monsters together. (DrawSummon)

The pieces of a called monster are loaded into a grid of 16 by 8 pieces. Each pose says which
blocks of 2 by 2 pieces of this grid it has. Most have several poses that share blocks.
"""

from ff4workshop.model.pictures import FLIP_X, Cell, Form, Picture
from ff4workshop.project.session import Session

GRID_COLUMNS, _GRID_ROWS = 16, 8
_BLANK, _BLANKS = 0xFF, 0xFE
_LEVIATAN, _MIST = 12, 9
_NEVER_SHOWN = {_MIST: 15, _LEVIATAN: 23}
"""They are in the list, but the game stays with the first pose. That of the Mist dragon is not
even a picture."""


def grid_of(session: Session, index: int) -> dict[int, int]:
    """Which piece is at which place of the grid."""
    grid, piece = {}, 0
    for value in session.entries("summonGraphicsMap")[index]:
        if value == 0xFF:
            break
        if value < GRID_COLUMNS * _GRID_ROWS:
            grid[value], piece = piece, piece + 1
    return grid


def pose_numbers(session: Session, index: int) -> list[int]:
    listed = dict.fromkeys(session.entries("summonPoses")[index])
    return [pose for pose in listed if pose != _NEVER_SHOWN.get(index)]


def _blocks(data: bytes, count: int) -> list[int | None]:
    """The first piece of each block, row by row."""
    result: list[int | None] = []
    at = 0
    while len(result) < count and at < len(data):
        if data[at] == _BLANKS and at + 1 < len(data):
            result += [None] * data[at + 1]
            at += 2
        else:
            result.append(None if data[at] == _BLANK else data[at])
            at += 1
    return (result + [None] * count)[:count]


def called_poses(
    session: Session, index: int, start: int, pieces: int, form: Form
) -> tuple[Picture, int]:
    """All poses next to each other, turned as they stand behind the party, and their number.

    Start is where the graphics begin, and pieces is how many there are.
    """
    grid, poses = grid_of(session, index), pose_numbers(session, index)
    _, _, across, down = session.entries("summonPlaces")[index]
    columns = across * 2 * len(poses)
    cells: list[Cell | None] = [None] * (columns * down * 2)
    for number, pose in enumerate(poses):
        blocks = _blocks(session.entries("summonFrame")[pose], across * down)
        for i, block in enumerate(blocks):
            if block is None:
                continue
            for part in range(4):
                # Everything is mirrored, so the right half of a block comes first.
                piece = grid.get(block + (part % 2 ^ 1) + part // 2 * GRID_COLUMNS)
                if piece is None or piece >= pieces:
                    continue
                x = (number * across + i % across) * 2 + part % 2
                y = i // across * 2 + part // 2
                cells[y * columns + x] = Cell(start + piece * form.size, FLIP_X)
    return Picture(form, columns, tuple(cells), 8), len(poses)
