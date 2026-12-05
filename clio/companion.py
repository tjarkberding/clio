"""Verbindet die Erkennung je Bild mit der Lernlogik und den Companion-Augen.

Läuft ohne Kamera und MediaPipe.
"""

from .head_yaw import YawSmoother
from .learning import Learning, Settings, Status
from .observation import Observation
from .phone_smoother import PhoneSmoother


class Companion:
    """Der Companion während eines Lernblocks ab start.

    companion_eyes bietet update(escalation_level) und wird nach jedem Bild aufgerufen.
    """

    def __init__(self, start: float, companion_eyes, settings: Settings = Settings()):
        self._companion_eyes = companion_eyes
        self._learning = Learning(start, settings)
        self._smoother = YawSmoother()
        self._phone_smoother = PhoneSmoother()

    def frame(
        self,
        now: float,
        present: bool | None,
        head_yaw_degrees: float | None,
        phone_visible: bool | None = None,
    ) -> Status:
        """Nimmt, was die Erkennung in einem Bild gesehen hat; Kopfdrehung ungeglättet."""
        smoothed = self._smoother.add(now, head_yaw_degrees)
        lost = head_yaw_degrees is None
        status = self._learning.observe(
            Observation(
                now,
                present=present,
                head_yaw_degrees=smoothed,
                phone_visible=self._phone_smoother.add(now, phone_visible),
                head_yaws_before_loss_degrees=self._smoother.last_seen() if lost else None,
            )
        )
        self._companion_eyes.update(status.escalation_level)
        return status

    def finish(self, now: float) -> Status:
        """Beendet den Lernblock; die Companion-Augen werden wieder ruhig."""
        status = self._learning.finish(now)
        self._companion_eyes.update(status.escalation_level)
        return status
