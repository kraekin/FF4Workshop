"""Helpers for lists that are filled again after a change."""

from PySide6.QtWidgets import QListWidget


def back_to(names: QListWidget, place: int) -> None:
    """Scroll a new list to where the old one was, and further only if the chosen row is hidden."""
    # Without this, Qt still thinks that the list is empty, and goes to its top.
    names.doItemsLayout()
    names.verticalScrollBar().setValue(place)
    if item := names.currentItem():
        names.scrollToItem(item)
