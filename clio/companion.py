"""Verbindet die Erkennung je Bild mit der Lernlogik und den Ausgaben.

Läuft ohne Kamera und MediaPipe.
"""

from .head_yaw import YawSmoother
from .learning import Learning, Settings, Status
from .observation import Observation


class Companion:
    """Der Companion während eines Lernblocks ab start.

    outputs bietet update(escalation_level) und wird nach jedem Bild aufgerufen.
    """

    def __init__(self, start: float, outputs, settings: Settings = Settings()):
        self._outputs = outputs
        self._learning = Learning(start, settings)
        self._smoother = YawSmoother()

    def frame(self, now: float, present: bool | None, head_yaw_degrees: float | None) -> Status:
        """Nimmt, was die Erkennung in einem Bild gesehen hat; Kopfdrehung ungeglättet."""
        smoothed = self._smoother.add(now, head_yaw_degrees)
        lost = head_yaw_degrees is None
        status = self._learning.observe(
            Observation(
                now,
                present=present,
                head_yaw_degrees=smoothed,
                head_yaws_before_loss_degrees=self._smoother.last_seen() if lost else None,
            )
        )
        self._outputs.update(status.escalation_level)
        return status

    def finish(self, now: float) -> Status:
        """Beendet den Lernblock; die Ausgaben gehen auf Stufe 0 zurück."""
        status = self._learning.finish(now)
        self._outputs.update(status.escalation_level)
        return status
