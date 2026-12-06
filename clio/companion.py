"""Verbindet die Erkennung je Bild mit der Lernlogik und den Companion-Augen.

Läuft ohne Kamera und MediaPipe.
"""

from .eyes import MAX_LOWERED_DEGREES, MIN_CLOSED_SCORE, EyeSmoother
from .head_yaw import YawSmoother
from .heart_gesture import HeartGesture
from .learning import Distraction, Reason, Settings
from .learning_unit import Command, LearningUnit, Phase, UnitStatus
from .observation import Observation
from .phone_smoother import PhoneSmoother
from .thumbs_up import Appeasement


class Companion:
    """Der Companion; eine Lerneinheit läuft erst nach Command.START.

    companion_eyes bietet update(escalation_level, joyful) und wird nach jedem Bild
    und jedem Befehl aufgerufen. Ist der Companion beschwichtigt, ist die Stufe 0;
    der gelieferte Stand nennt weiter die der Lernlogik.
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
        self._appeasement = Appeasement()
        self.is_angry = False  # meckert nach dem letzten Bild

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
        eyes_angry: bool = False,
        thumb_found: bool | None = None,
    ) -> UnitStatus:
        """Nimmt, was die Erkennung in einem Bild gesehen hat; alle Werte ungeglättet.

        phone_visible, heart_found und thumb_found sind die Ergebnisse der Handy- und
        der Gestensuche; None, wenn nicht gesucht wurde. eyes_angry: Die Augen sind aus
        einem Grund böse, den die Lernlogik noch nicht zählt; das Herz bewirkt dann
        nichts, der Daumen hoch beschwichtigt auch das.
        """
        eyes_closed, head_upright = self._eyes.add(now, eye_closure, head_lowered_degrees)
        smoothed = self._smoother.add(now, head_yaw_degrees)
        lost = head_yaw_degrees is None
        heart_shown = self._heart.see(now, heart_found)
        thumb_shown = self._appeasement.see(now, thumb_found)
        status = self._unit.observe(
            Observation(
                now,
                present=present,
                head_yaw_degrees=smoothed,
                phone_visible=self._phone_smoother.add(now, phone_visible),
                head_yaws_before_loss_degrees=self._smoother.last_seen() if lost else None,
                eyes_closed=eyes_closed,
                head_upright=head_upright,
                gesture_shown=heart_shown or thumb_shown,
            )
        )
        if status.phase is not Phase.ENDED:
            self._heart.react(now, blocked=eyes_angry or status.distraction is not None)
        complaining = eyes_angry or status.escalation_level > 0
        self._appeasement.react(
            complaining,
            interrupted=status.interruption_time > 0,
            absent=status.distraction is Reason.ABSENT,
        )
        self.is_angry = complaining and not self.appeased
        return self._show(status, now)

    @property
    def appeased(self) -> bool:
        """Ob ein Daumen hoch das Meckern abgestellt hat."""
        return self._appeasement.appeased

    def _show(self, status: UnitStatus, now: float) -> UnitStatus:
        if self._companion_eyes is not None:
            joyful = status.phase is not Phase.ENDED and self._heart.joyful(now)
            level = 0 if self.appeased else status.escalation_level
            self._companion_eyes.update(level, joyful)
        return status
