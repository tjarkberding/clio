"""Verbindet die Erkennung je Bild mit der Lernlogik und den Companion-Augen.

Läuft ohne Kamera und MediaPipe.
"""

from .eyes import MAX_LOWERED_DEGREES, MIN_CLOSED_SCORE, EyeSmoother
from .head_yaw import YawSmoother
from .heart_gesture import HeartGesture
from .learning import Distraction, Settings
from .learning_unit import Command, LearningUnit, Phase, UnitStatus
from .observation import Observation
from .phone_smoother import PhoneSmoother


class Companion:
    """Der Companion; eine Lerneinheit läuft erst nach Command.START.

    companion_eyes bietet update(escalation_level, joyful) und wird nach jedem Bild
    und jedem Befehl aufgerufen.
    """

    def __init__(
        self,
        companion_eyes,
        settings: Settings = Settings(),
        min_closed_score: float = MIN_CLOSED_SCORE,
        max_lowered_degrees: float = MAX_LOWERED_DEGREES,
        heart: HeartGesture | None = None,
    ):
        self._companion_eyes = companion_eyes
        self._unit = LearningUnit(settings)
        self._smoother = YawSmoother()
        self._eyes = EyeSmoother(min_closed_score, max_lowered_degrees)
        self._phone_smoother = PhoneSmoother()
        self._heart = heart or HeartGesture()

    def command(self, command: Command, now: float) -> UnitStatus:
        """Nimmt einen Befehl von Button oder Dashboard."""
        return self._show(self._unit.command(command, now), now)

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
        heart_found: bool | None = None,
        heart_blocked: bool = False,
    ) -> UnitStatus:
        """Nimmt, was die Erkennung in einem Bild gesehen hat; alle Werte ungeglättet.

        phone_visible und heart_found sind die Ergebnisse der Handy- und der
        Herzsuche; None, wenn nicht gesucht wurde. heart_blocked: Die Augen sind aus
        einem Grund böse, den die Lernlogik noch nicht zählt; das Herz bewirkt dann nichts.
        """
        eyes_closed, head_upright = self._eyes.add(now, eye_closure, head_lowered_degrees)
        smoothed = self._smoother.add(now, head_yaw_degrees)
        lost = head_yaw_degrees is None
        heart_shown = self._heart.see(now, heart_found)
        status = self._unit.observe(
            Observation(
                now,
                present=present,
                head_yaw_degrees=smoothed,
                phone_visible=self._phone_smoother.add(now, phone_visible),
                head_yaws_before_loss_degrees=self._smoother.last_seen() if lost else None,
                eyes_closed=eyes_closed,
                head_upright=head_upright,
                heart_shown=heart_shown,
            )
        )
        if status.phase is not Phase.ENDED:
            self._heart.react(now, blocked=heart_blocked or status.distraction is not None)
        return self._show(status, now)

    def _show(self, status: UnitStatus, now: float) -> UnitStatus:
        if self._companion_eyes is not None:
            joyful = status.phase is not Phase.ENDED and self._heart.joyful(now)
            self._companion_eyes.update(status.escalation_level, joyful)
        return status
