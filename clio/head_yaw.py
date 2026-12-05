"""Rohe Kopfdrehung und Neigung aus der Kopflage des Gesichtsmodells (face_landmarker).

Grad, 0 zur Kamera; Drehung zur eigenen linken Seite und gesenkter Kopf positiv.
Die Arbeitsrichtung legt die Lernlogik fest. Läuft ohne Kamera und MediaPipe.
"""

import math
import statistics
from collections import deque

from .recent_values import RecentValues

BEFORE_LOSS_VALUES = 5  # so viele zuletzt gesehene Winkel bleiben erhalten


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


def matrix_lowered_degrees(matrix) -> float | None:
    """Wie weit die Blickachse des Kopfes nach unten zeigt; None, wenn unbrauchbar.

    matrix wie bei matrix_yaw_degrees; y der dritten Spalte zeigt nach oben.
    """
    x, y, z = (float(matrix[row][2]) for row in range(3))
    if not all(map(math.isfinite, (x, y, z))) or x == y == z == 0:
        return None
    return math.degrees(math.atan2(-y, math.hypot(x, z)))


class YawSmoother:
    """Median der Winkel der letzten Bilder (siehe RecentValues)."""

    def __init__(self) -> None:
        self._values = RecentValues()
        # Die zuletzt gesehenen Winkel, unabhängig von ihrem Alter.
        self._last_seen: deque[float] = deque(maxlen=BEFORE_LOSS_VALUES)

    def add(self, now: float, yaw: float | None) -> float | None:
        """Nimmt den Winkel eines Bildes und liefert den geglätteten.

        None, wenn das Bild unbekannt ist oder noch zu wenige Werte vorliegen.
        """
        if yaw is not None:
            self._last_seen.append(yaw)
        values = self._values.add(now, yaw)
        if values is None:
            return None
        # Abweichungen vom neuesten Wert, damit der Sprung bei +/-180 Grad nicht stört.
        offset = statistics.median(math.remainder(v - yaw, 360) for v in values)
        return math.remainder(yaw + offset, 360)

    def last_seen(self) -> tuple[float, ...] | None:
        """Die zuletzt gesehenen Winkel, ungeglättet; None, wenn es noch keine gab.

        Anders als der Median aus add zeigen sie eine schnelle Drehung kurz vor
        dem Verlust des Gesichts.
        """
        return tuple(self._last_seen) or None
