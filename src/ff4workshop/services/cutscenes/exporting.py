"""The cutscenes of a project, ready to be written into an expanded ROM."""

from ff4workshop.errors import DataError, ExportError
from ff4workshop.project.session import Session
from ff4workshop.rom.space import CUTSCENES
from ff4workshop.services.cutscenes.compiling import build_cutscenes, check_cutscene, room_needed
from ff4workshop.services.cutscenes.names import own_numbers, title
from ff4workshop.services.cutscenes.zoom import zoom_of

CUTSCENE_ROOM = sum(map(len, CUTSCENES))


def cutscene_data(session: Session) -> list[tuple[int, bytes]]:
    """Everything that patches/cutscenes.asm reads, with its offsets in the ROM."""
    entries, zoom = session.entries("cutscenes"), zoom_of(session.rom)
    scenes = {number: entries[number] for number in own_numbers(session)}
    for number, scene in scenes.items():
        try:
            check_cutscene(zoom, scene, CUTSCENES)
        except DataError as error:
            raise ExportError(f'The cutscene "{title(session, number)}": {error}') from error
    try:
        return build_cutscenes(zoom, scenes, CUTSCENES) if scenes else []
    except DataError as error:
        raise ExportError(f"Cutscenes: {error}") from error


def cutscene_bytes(session: Session) -> int:
    """How much room the cutscenes take in the ROM."""
    entries = session.entries("cutscenes")
    scenes = [entries[number] for number in own_numbers(session)]
    return room_needed(zoom_of(session.rom), scenes, CUTSCENES)
