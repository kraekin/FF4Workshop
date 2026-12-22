"""Naming one text of the game."""

from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class TextRef:
    table: str
    index: int
    line: int | None = None
    """Only for map dialogue, where one entry holds every line of a map."""
