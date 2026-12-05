"""Rohe Kopfdrehung aus der Kopflage des Gesichtsmodells (face_landmarker).

Grad, 0 zur Kamera, zur eigenen linken Seite positiv. Die Arbeitsrichtung legt
die Lernlogik fest. Läuft ohne Kamera und MediaPipe.
"""

import math
import statistics
from collections import deque

WINDOW_SECONDS = 0.5
MIN_VALUES = 3  # darunter könnte ein einzelner Ausreißer durchkommen
BEFORE_LOSS_VALUES = 3  # ihr Median: mindestens zwei müssen sich einig sein


def matrix_yaw_degrees(matrix) -> float | None:
    """Drehung der Blickachse des Kopfes um die Senkrechte; None, wenn unbrauchbar.

    matrix ist die 4x4-Transformationsmatrix eines Gesichts (Zeile, Spalte). Ihre
    dritte Spalte zeigt aus dem Gesicht heraus: x nach rechts im Bild, z zur
    Kamera.
    """
    x, z = float(matrix[0][2]), float(matrix[2][2])
    if not (math.isfinite(x) and math.isfinite(z)) or x == z == 0:
        return None
    return math.degrees(math.atan2(x, z))


class YawSmoother:
    """Median der Winkel der letzten WINDOW_SECONDS."""

    def __init__(self) -> None:
        self._values: deque[tuple[float, float]] = deque()  # (Zeit, Winkel)
        # Die zuletzt gesehenen Winkel, unabhängig von ihrem Alter.
        self._last_seen: deque[float] = deque(maxlen=BEFORE_LOSS_VALUES)

    def add(self, now: float, yaw: float | None) -> float | None:
        """Nimmt den Winkel eines Bildes und liefert den geglätteten.

        None, wenn das Bild unbekannt ist oder noch zu wenige Werte vorliegen.
        """
        while self._values and now - self._values[0][0] > WINDOW_SECONDS:
            self._values.popleft()
        if yaw is None:
            return None
        self._values.append((now, yaw))
        self._last_seen.append(yaw)
        if len(self._values) < MIN_VALUES:
            return None
        return _median_around(yaw, [v for _, v in self._values])

    def last_seen(self) -> float | None:
        """Median der letzten gesehenen Winkel; None, solange es noch zu wenige sind.

        Anders als add reagiert er auf eine schnelle Drehung kurz vor dem
        Verlust des Gesichts.
        """
        if len(self._last_seen) < BEFORE_LOSS_VALUES:
            return None
        return _median_around(self._last_seen[-1], self._last_seen)


def _median_around(newest: float, angles) -> float:
    # Abweichungen vom neuesten Wert, damit der Sprung bei +/-180 Grad nicht stört.
    offset = statistics.median(math.remainder(a - newest, 360) for a in angles)
    return math.remainder(newest + offset, 360)
