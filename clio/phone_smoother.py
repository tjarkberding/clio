"""Überbrückt Bilder, auf denen die Objekterkennung ein liegendes Handy nicht findet.

Läuft ohne Kamera und MediaPipe.
"""

# So lange gilt ein Handy nach dem letzten Fund noch als sichtbar. Am Aufbau nachstellen.
HOLD_SECONDS = 1.0


class PhoneSmoother:
    """Ein Handy bleibt nach dem letzten Fund HOLD_SECONDS lang sichtbar."""

    def __init__(self) -> None:
        self._last_found: float | None = None

    def add(self, now: float, found: bool | None) -> bool | None:
        """Nimmt das Ergebnis eines Bildes und liefert, ob ein Handy sichtbar ist."""
        if found:
            self._last_found = now
        if self._last_found is not None and now - self._last_found <= HOLD_SECONDS:
            return True
        return found
