"""The menus with everything that can be added to a cutscene."""

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QWidget

from ff4workshop.model.cutscene import Actor, Key, Kind
from ff4workshop.services.cutscenes.kinds import object_kinds
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.cutscenes.sections import EFFECT_NAMES
from ff4workshop.ui.cutscene_stage import frame_image

_ICON = QSize(24, 24)


def object_menu(parent: QWidget, pictures: CutscenePictures, add: Callable[[int], None]) -> QMenu:
    menu = QMenu(parent)
    for kind in object_kinds().values():
        actor = Actor(kind.number, kind.colours, (Key(0, 0, 0),))
        left, top, right, bottom = kind.pictures[0].box
        frame = pictures.object_picture(actor, kind.pictures[0])
        image = frame_image(frame, right - left, bottom - top, clear=True)
        if image.width() > _ICON.width() or image.height() > _ICON.height():
            image = image.scaled(_ICON, Qt.AspectRatioMode.KeepAspectRatio)
        action = menu.addAction(QIcon(QPixmap.fromImage(image)), kind.name)
        action.triggered.connect(lambda _=False, number=kind.number: add(number))
    return menu


def effect_menu(parent: QWidget, add: Callable[[Kind], None]) -> QMenu:
    menu = QMenu(parent)
    for kind, name in EFFECT_NAMES.items():
        if kind in (Kind.SHAKE, Kind.SOUND):
            menu.addSeparator()
        action = menu.addAction(name)
        action.triggered.connect(lambda _=False, kind=kind: add(kind))
    return menu
