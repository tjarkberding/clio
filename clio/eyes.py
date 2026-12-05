"""Augen geschlossen und Kopf aufrecht, aus den Werten des Gesichtsmodells.

Wie lange die Augen zu sein müssen, bewertet die Lernlogik. Läuft ohne Kamera
und MediaPipe.
"""

import math
import statistics

from .recent_values import RecentValues

# Startwerte, noch nicht am Aufbau geprüft (#13).
# Ab diesem Lidschlusswert (0 offen bis 1 zu) gelten die Augen als geschlossen.
MIN_CLOSED_SCORE = 0.5
# Weiter gesenkt ist der Kopf nicht mehr aufrecht. Gemessen wird gegen die Kamera.
MAX_LOWERED_DEGREES = 15.0
BLINK_NAMES = ("eyeBlinkLeft", "eyeBlinkRight")


def closure_score(blendshapes) -> float | None:
    """Lidschlusswert des offeneren Auges, damit Zwinkern nicht als zu zählt.

    blendshapes sind die Kategorien eines Gesichts (category_name, score).
    None, wenn ein Auge fehlt.
    """
    scores = [c.score for c in blendshapes if c.category_name in BLINK_NAMES]
    return float(min(scores)) if len(scores) == len(BLINK_NAMES) else None


class EyeSmoother:
    """Macht aus den Werten je Bild "Augen geschlossen" und "Kopf aufrecht".

    Beides über den Median der letzten Bilder, damit Blinzeln und einzelne
    Fehlmessungen nichts ändern.
    """

    def __init__(
        self,
        min_closed_score: float = MIN_CLOSED_SCORE,
        max_lowered_degrees: float = MAX_LOWERED_DEGREES,
    ) -> None:
        self._min_closed_score = min_closed_score
        self._max_lowered_degrees = max_lowered_degrees
        self._closure = RecentValues()
        self._lowered = RecentValues()

    def add(
        self, now: float, closure: float | None, lowered_degrees: float | None
    ) -> tuple[bool | None, bool | None]:
        """(Augen geschlossen, Kopf aufrecht); je None, wenn nicht beurteilbar."""
        closure_median = _median(self._closure.add(now, _finite(closure)))
        lowered_median = _median(self._lowered.add(now, _finite(lowered_degrees)))
        return (
            None if closure_median is None else closure_median >= self._min_closed_score,
            None if lowered_median is None else lowered_median <= self._max_lowered_degrees,
        )


def _median(values: list[float] | None) -> float | None:
    return None if values is None else statistics.median(values)


def _finite(value: float | None) -> float | None:
    return value if value is not None and math.isfinite(value) else None
