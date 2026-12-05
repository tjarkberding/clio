"""Verbindet die Erkennung je Bild mit der Lernlogik und den Companion-Augen.

Läuft ohne Kamera und MediaPipe.
"""

from .eyes import MAX_LOWERED_DEGREES, MIN_CLOSED_SCORE, EyeSmoother
from .head_yaw import YawSmoother
from .learning import Distraction, Settings
from .learning_unit import Command, LearningUnit, UnitStatus
from .observation import Observation
from .phone_smoother import PhoneSmoother


class Companion:
    """Der Companion; eine Lerneinheit läuft erst nach Command.START.

    companion_eyes bietet update(escalation_level) und wird nach jedem Bild und
    jedem Befehl aufgerufen.
    """

    def __init__(
        self,
        companion_eyes,
        settings: Settings = Settings(),
        min_closed_score: float = MIN_CLOSED_SCORE,
        max_lowered_degrees: float = MAX_LOWERED_DEGREES,
    ):
        self._companion_eyes = companion_eyes
        self._unit = LearningUnit(settings)
        self._smoother = YawSmoother()
        self._eyes = EyeSmoother(min_closed_score, max_lowered_degrees)
        self._phone_smoother = PhoneSmoother()
        self.phone_visible: bool | None = None

    def command(self, command: Command, now: float) -> UnitStatus:
        """Nimmt einen Befehl von Button oder Dashboard."""
        return self._show(self._unit.command(command, now))

    def status(self, now: float) -> UnitStatus:
        return self._unit.status(now)

    def timeline(self, now: float) -> list[Distraction]:
        return self._unit.timeline(now)

    def frame(
        self,
        now: float,
        present: bool | None,
        head_yaw_degrees: float | None,
        eye_closure: float | None = None,
        head_lowered_degrees: float | None = None,
        phone_visible: bool | None = None,
    ) -> UnitStatus:
        """Nimmt, was die Erkennung in einem Bild gesehen hat; alle Werte ungeglättet.

        phone_visible ist das Ergebnis der Handysuche; None, wenn nicht gesucht wurde.
        """
        eyes_closed, head_upright = self._eyes.add(now, eye_closure, head_lowered_degrees)
        smoothed = self._smoother.add(now, head_yaw_degrees)
        lost = head_yaw_degrees is None
        self.phone_visible = self._phone_smoother.add(now, phone_visible)
        status = self._unit.observe(
            Observation(
                now,
                present=present,
                head_yaw_degrees=smoothed,
                phone_visible=self.phone_visible,
                head_yaws_before_loss_degrees=self._smoother.last_seen() if lost else None,
                eyes_closed=eyes_closed,
                head_upright=head_upright,
            )
        )
        return self._show(status)

    def _show(self, status: UnitStatus) -> UnitStatus:
        if self._companion_eyes is not None:
            self._companion_eyes.update(status.escalation_level)
        return status
