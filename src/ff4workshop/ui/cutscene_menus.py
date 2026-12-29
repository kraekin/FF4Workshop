"""The menus with everything that can be added to a cutscene."""

from collections.abc import Callable
from itertools import pairwise

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QWidget

from ff4workshop.model.cutscene import Actor, Cutscene, Key, Kind
from ff4workshop.services.cutscenes.effect_sections import EFFECT_NAMES
from ff4workshop.services.cutscenes.kinds import PARTY, object_kinds
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.ui.cutscene_stage import frame_image

_ICON = QSize(24, 24)


_ONLY_WORLDS = "Only on a world map"
_ONLY_ROOMS = "Only on a map with rooms"


def _allow(action: QAction, allowed: bool, why: str) -> None:
    """Switch it on or off, and say why it is off."""
    action.setEnabled(allowed)
    name = action.data()
    action.setText(name if allowed else f"{name}   ({why})")


def object_menu(
    parent: QWidget, pictures: CutscenePictures, add: Callable[[int], None],
    scene: Callable[[], Cutscene],
) -> QMenu:  # fmt: skip
    menu, actions = QMenu(parent), []
    # The party is what most cutscenes need, on every kind of map.
    kinds = sorted(object_kinds().values(), key=lambda kind: kind.colours != PARTY)
    for before, kind in pairwise((None, *kinds)):
        if before and (before.colours == PARTY) != (kind.colours == PARTY):
            menu.addSeparator()
        actor = Actor(kind.number, kind.colours, (Key(0, 0, 0),))
        left, top, right, bottom = kind.pictures[0].box
        frame = pictures.object_picture(actor, kind.pictures[0])
        image = frame_image(frame, right - left, bottom - top, clear=True)
        if image.width() > _ICON.width() or image.height() > _ICON.height():
            image = image.scaled(_ICON, Qt.AspectRatioMode.KeepAspectRatio)
        action = menu.addAction(QIcon(QPixmap.fromImage(image)), kind.name)
        action.setData(kind.name)
        action.triggered.connect(lambda _=False, number=kind.number: add(number))
        actions.append((action, kind))

    def look() -> None:
        for action, kind in actions:
            _allow(action, kind.in_rooms or not scene().is_room, _ONLY_WORLDS)

    menu.aboutToShow.connect(look)
    return menu


def effect_menu(
    parent: QWidget, add: Callable[[Kind], None], scene: Callable[[], Cutscene]
) -> QMenu:
    menu = QMenu(parent)
    for kind, name in EFFECT_NAMES.items():
        if kind in (Kind.SHAKE, Kind.EXPLOSIONS, Kind.SOUND, Kind.TILES):
            menu.addSeparator()
        action = menu.addAction(name)
        action.triggered.connect(lambda _=False, kind=kind: add(kind))
        if kind is Kind.LAYER:
            action.setData(name)
            menu.aboutToShow.connect(
                lambda action=action: _allow(action, scene().is_room, _ONLY_ROOMS)
            )
    return menu
