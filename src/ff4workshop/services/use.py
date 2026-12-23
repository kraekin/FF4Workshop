"""A place in the game where something is used, which a window can show."""

from dataclasses import dataclass

from ff4workshop.model.data_refs import DataRef


@dataclass(frozen=True)
class Use:
    text: str
    place: tuple[int, int, int] | None = None
    """The map and tile to show."""
    event: int | None = None
    data: DataRef | None = None
    """An item, monster, battle or other thing that has a page."""
