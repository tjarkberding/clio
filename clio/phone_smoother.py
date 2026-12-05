"""Macht aus den Ergebnissen der Handysuche, was die Beobachtung über das Handy sagt.

Die Objekterkennung läuft nicht auf jedem Bild und findet ein liegendes Handy
nicht jedes Mal. Läuft ohne Kamera und MediaPipe.
"""

# Startwert: So lange nach dem letzten Fund ist unklar, ob das Handy weg ist. Am Aufbau nachstellen.
UNSURE_SECONDS = 2.0


class PhoneSmoother:
    """Ein Fund gilt bis zur nächsten Suche; ein Fehlschlag verneint nicht sofort.

    Kurz nach einem Fund ist das Handy nach einem Fehlschlag unbekannt (None).
    Die Lernlogik lässt die Unterbrechung dann ruhen: Wird das Handy wieder
    gefunden, läuft sie samt Lücke weiter, sonst endet sie am Beginn der Lücke.
    """

    def __init__(self) -> None:
        self._last_result: bool | None = None  # None: noch nie gesucht
        self._last_found_at: float | None = None

    def add(self, now: float, found: bool | None) -> bool | None:
        """Nimmt das Ergebnis eines Bildes (None: nicht gesucht) und liefert, ob ein Handy sichtbar ist."""
        if found is not None:
            self._last_result = found
            if found:
                self._last_found_at = now
        if self._last_result:
            return True
        if self._last_found_at is not None and now - self._last_found_at <= UNSURE_SECONDS:
            return None
        return self._last_result
