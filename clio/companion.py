"""Verbindet die Erkennung je Bild mit der Lernlogik und den Companion-Augen.

Läuft ohne Kamera und MediaPipe.
"""

from .head_yaw import YawSmoother
from .learning import Learning, Settings, Status
from .observation import Observation


class Companion:
    """Ein Lernblock ab start.

    eyes bietet show(escalation_level) und wird nach jedem Bild aufgerufen.
    """

    def __init__(self, start: float, eyes, settings: Settings = Settings()):
        self._eyes = eyes
        self._learning = Learning(start, settings)
        self._smoother = YawSmoother()

    def frame(self, now: float, present: bool | None, head_yaw_degrees: float | None) -> Status:
        """Nimmt, was die Erkennung in einem Bild gesehen hat; Kopfdrehung ungeglättet."""
        status = self._learning.observe(
            Observation(
                now,
                present=present,
                head_yaw_degrees=self._smoother.add(now, head_yaw_degrees),
            )
        )
        self._eyes.show(status.escalation_level)
        return status

    def finish(self, now: float) -> Status:
        """Beendet den Lernblock; die Companion-Augen werden wieder ruhig."""
        status = self._learning.finish(now)
        self._eyes.show(status.escalation_level)
        return status
