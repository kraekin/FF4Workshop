"""Errors with messages meant to be shown to the user."""


class WorkshopError(Exception):
    """Base class for every expected failure."""


class RomError(WorkshopError):
    """The ROM is missing, damaged or not the supported version."""


class DataError(WorkshopError):
    """Game data cannot be read or written as described."""


class ProjectError(WorkshopError):
    """A project file or edit is not valid."""


class ExportError(WorkshopError):
    """An edited ROM cannot be built safely."""


class SimulationError(WorkshopError):
    """Game code did something the simulator does not support."""
