"""Ob eine Geste gerade gezeigt und lange genug gehalten wird.

Läuft ohne Kamera und MediaPipe. Die Zeiten kommen von außen, in Sekunden
einer monotonen Uhr.
"""

import math

HOLD_SECONDS = 1.0
# So kurz nach dem letzten Fund verneint eine erfolglose Suche die Geste noch nicht.
GAP_SECONDS = 0.5
# Wurde so lange kein Bild gezeigt, beginnt das Halten von vorn.
UNWATCHED_SECONDS = 2.0


class HeldGesture:
    def __init__(self) -> None:
        self._since: float | None = None  # Beginn der gezeigten Geste
        self._last_found = 0.0
        self._last_seen = -math.inf  # zuletzt ein Bild bekommen

    @property
    def shown(self) -> bool:
        return self._since is not None

    @property
    def held(self) -> bool:
        return self.shown and self._last_found - self._since >= HOLD_SECONDS

    def see(self, now: float, found: bool | None) -> bool:
        """Nimmt das Ergebnis der Suche (None: nicht gesucht) und liefert, ob die Geste gezeigt wird.

        Ein Fund gilt bis zur nächsten Suche, auch bei niedriger Bildrate.
        """
        unwatched = now - self._last_seen > UNWATCHED_SECONDS
        self._last_seen = now
        if unwatched or (found is False and now - self._last_found > GAP_SECONDS):
            self._since = None
        if found:
            if self._since is None:
                self._since = now
            self._last_found = now
        return self.shown
