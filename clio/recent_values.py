"""Die Werte der letzten Bilder, für den Median gegen einzelne Ausreißer."""

from collections import deque

WINDOW_SECONDS = 0.5
MIN_VALUES = 3  # darunter könnte ein einzelner Ausreißer durchkommen


class RecentValues:
    """Die Werte der letzten WINDOW_SECONDS."""

    def __init__(self) -> None:
        self._values: deque[tuple[float, float]] = deque()  # (Zeit, Wert)

    def add(self, now: float, value: float | None) -> list[float] | None:
        """Nimmt den Wert eines Bildes und liefert die des Fensters.

        None, wenn das Bild unbekannt ist oder noch zu wenige Werte vorliegen.
        """
        while self._values and now - self._values[0][0] > WINDOW_SECONDS:
            self._values.popleft()
        if value is None:
            return None
        self._values.append((now, value))
        if len(self._values) < MIN_VALUES:
            return None
        return [v for _, v in self._values]
