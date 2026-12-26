"""Where the user has been, for the back and forward buttons."""


class Visits[Spot]:
    def __init__(self) -> None:
        self._spots: list[Spot] = []
        self._at = -1

    def note(self, spot: Spot, same: bool = False) -> None:
        """Remember a place. The same one is only seen in another way, so it is replaced."""
        if same and self._spots:
            self._spots[self._at] = spot
            return
        del self._spots[self._at + 1 :]
        self._spots.append(spot)
        self._at += 1

    def can_go(self, step: int) -> bool:
        return 0 <= self._at + step < len(self._spots)

    def go(self, step: int) -> Spot:
        self._at += step
        return self._spots[self._at]
