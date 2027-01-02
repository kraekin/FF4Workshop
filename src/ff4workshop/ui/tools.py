"""The names of the drawing tools for maps."""

from enum import Enum


class Tool(Enum):
    SELECT = "Select"
    PENCIL = "Pencil"
    RECTANGLE = "Rectangle"
    FILL = "Fill"
    ROOM = "Room"
    PICK = "Pick"
