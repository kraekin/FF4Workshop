"""The user guide: its links, its place in the menu, and the names it uses."""

import os
import re
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ff4workshop.ui import main_menus
from ff4workshop.ui.main_window import MainWindow

ROOT = Path(__file__).parents[1]
GUIDE = ROOT / "docs/GUIDE.md"


def _places(text: str) -> set[str]:
    heads = re.findall(r"^#+ (.+)$", text, re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", head.lower()).replace(" ", "-") for head in heads}


def test_its_links_lead_somewhere():
    text = GUIDE.read_text(encoding="utf-8")
    for link in re.findall(r"\]\(([^)]+)\)", text):
        if link.startswith("http"):
            continue
        file, _, place = link.partition("#")
        target = (GUIDE.parent / file).resolve() if file else GUIDE
        assert target.is_file(), link
        assert not place or place in _places(target.read_text(encoding="utf-8")), link


def test_the_help_menu_opens_it(app, monkeypatch, tmp_path):
    monkeypatch.setenv("FF4WORKSHOP_SETTINGS", str(tmp_path / "settings"))
    opened = []
    monkeypatch.setattr(main_menus.QDesktopServices, "openUrl", lambda url: opened.append(url))
    window = MainWindow()
    try:
        menus = {action.text(): action.menu() for action in window.menuBar().actions()}
        actions = {action.text(): action for action in menus["&Help"].actions()}
        assert actions["&User guide"].isEnabled()  # Also without a project.
        actions["&User guide"].trigger()
        assert [url.toString() for url in opened] == [main_menus.GUIDE]
        assert main_menus.GUIDE.endswith(GUIDE.relative_to(ROOT).as_posix())

        # What the guide calls "Menu > Entry" exists.
        names = {
            f"{menu.replace('&', '')} > {action.text().replace('&', '').removesuffix('...')}"
            for menu, inside in menus.items()
            for action in inside.actions()
        }
        named = re.findall(r"\*\*(\w[\w ]+ > [^*]+)\*\*", GUIDE.read_text(encoding="utf-8"))
        assert named and set(named) <= names, set(named) - names
    finally:
        window.close()
        window.deleteLater()
