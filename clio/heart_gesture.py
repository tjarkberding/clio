"""Die Herz-Geste: aus Handpunkten wird, ob der Companion sich freut.

Läuft ohne Kamera und MediaPipe. Die Zeiten kommen von außen, in Sekunden
einer monotonen Uhr.
"""

import math

# Punkte des Hand-Modells.
WRIST, THUMB_TIP, INDEX_TIP, MIDDLE_BASE = 0, 4, 8, 9
# Abstände als Vielfaches der Handlänge (Handgelenk bis Grundgelenk Mittelfinger).
TOUCHING = 0.6  # Zeigefinger- und Daumenspitzen höchstens so weit auseinander
HEIGHT = 0.4  # Zeigefingerspitzen mindestens so weit über den Daumenspitzen
WRISTS_APART = 1.0

HOLD_SECONDS = 1.0
# So kurz nach dem letzten Fund verneint eine erfolglose Suche das Herz noch nicht.
GAP_SECONDS = 0.5
# Wurde so lange kein Bild gezeigt, beginnt das Halten von vorn.
UNWATCHED_SECONDS = 2.0
JOY_SECONDS = 3.0
COOLDOWN_SECONDS = 60.0  # frühestens so lange nach dem letzten Mal wieder


def heart_measures(hands) -> dict[str, float] | None:
    """Die Maße zweier Hände. hands: je Hand 21 (x, y) in Pixeln, y nach unten."""
    if len(hands) != 2:
        return None
    a, b = hands
    size = (math.dist(a[WRIST], a[MIDDLE_BASE]) + math.dist(b[WRIST], b[MIDDLE_BASE])) / 2
    if size == 0:
        return None
    index_y = (a[INDEX_TIP][1] + b[INDEX_TIP][1]) / 2
    thumb_y = (a[THUMB_TIP][1] + b[THUMB_TIP][1]) / 2
    return {
        "Zeigefinger": math.dist(a[INDEX_TIP], b[INDEX_TIP]) / size,
        "Daumen": math.dist(a[THUMB_TIP], b[THUMB_TIP]) / size,
        "Höhe": (thumb_y - index_y) / size,
        "Handgelenke": math.dist(a[WRIST], b[WRIST]) / size,
    }


def is_heart(hands) -> bool:
    measures = heart_measures(hands)
    return (
        measures is not None
        and measures["Zeigefinger"] <= TOUCHING
        and measures["Daumen"] <= TOUCHING
        and measures["Höhe"] >= HEIGHT
        and measures["Handgelenke"] >= WRISTS_APART
    )


class HeartGesture:
    """Je Bild erst see, dann react.

    Wird das Herz HOLD_SECONDS gehalten, freut sich der Companion für
    JOY_SECONDS, höchstens einmal je COOLDOWN_SECONDS.
    """

    def __init__(self) -> None:
        self._since: float | None = None  # Beginn des gezeigten Herzens
        self._last_found = 0.0
        self._last_seen = -math.inf  # zuletzt ein Bild bekommen
        self._answered = False  # ob dieses Herz schon beantwortet oder abgewiesen ist
        self._joy_until = -math.inf
        self._next_allowed = -math.inf

    def see(self, now: float, found: bool | None) -> bool:
        """Nimmt das Ergebnis der Suche (None: nicht gesucht) und liefert, ob ein Herz gezeigt wird.

        Ein Fund gilt bis zur nächsten Suche, auch bei niedriger Bildrate.
        """
        unwatched = now - self._last_seen > UNWATCHED_SECONDS
        self._last_seen = now
        if unwatched or (found is False and now - self._last_found > GAP_SECONDS):
            self._since = None
            self._answered = False
        if found:
            if self._since is None:
                self._since = now
            self._last_found = now
        return self._since is not None

    def react(self, now: float, blocked: bool) -> bool:
        """Liefert, ob der Companion sich freut. blocked: Das Herz bewirkt gerade nichts."""
        held = self._since is not None and self._last_found - self._since >= HOLD_SECONDS
        if held and not self._answered:
            self._answered = True
            if not blocked and now >= self._next_allowed:
                self._joy_until = now + JOY_SECONDS
                self._next_allowed = now + COOLDOWN_SECONDS
        if blocked:
            self._joy_until = -math.inf
        return self.joyful(now)

    def joyful(self, now: float) -> bool:
        return now < self._joy_until
