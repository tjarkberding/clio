"""Lernlogik: aus Beobachtungen werden Lernzeit, Ablenkung und Eskalationsstufe.

Die Lernlogik liest keine Uhr; alle Zeiten kommen von außen, in Sekunden auf
derselben monotonen Zeitachse. Sie bildet bisher genau einen Lernblock ab.
"""

import math
from dataclasses import dataclass
from enum import Enum

from .observation import Observation


class Reason(Enum):
    """Anlass; treffen mehrere zu, gilt der zuerst genannte."""

    ABSENT = "absent"  # Abwesenheit
    HEAD_TURNED = "head_turned"
    PHONE = "phone"
    EYES_CLOSED = "eyes_closed"  # geschlossene Augen bei aufrechtem Kopf
    GAZE_AWAY = "gaze_away"


@dataclass(frozen=True)
class Settings:
    tolerance: float = 10.0  # Sekunden
    escalation: tuple[float, float, float] = (10.0, 20.0, 40.0)  # Sekunden je Stufe
    # So lange darf der Wert hinter dem Anlass unbekannt sein, ohne die Unterbrechung zu beenden.
    unknown_gap: float = 2.0  # Sekunden
    # None: Arbeitsrichtung noch nicht festgelegt, Kopfdrehung zählt dann nicht.
    working_direction_degrees: float | None = None
    # Startwert aus dem Pose-Vorversuch (Issue #17), am Aufbau nachstellen.
    head_turn_threshold_degrees: float = 20.0

    def __post_init__(self):
        first, second, third = self.escalation
        if not 0 <= self.tolerance <= first <= second <= third or first <= 0:
            raise ValueError(
                "Erwartet: 0 <= Toleranzschwelle <= Stufe 1 <= Stufe 2 <= Stufe 3, Stufe 1 > 0"
            )
        if not self.unknown_gap >= 0:  # weist auch NaN ab
            raise ValueError("Die erlaubte Lücke darf nicht negativ sein")
        if not 0 <= self.head_turn_threshold_degrees <= 180:
            raise ValueError("Die Schwelle der Kopfdrehung muss zwischen 0 und 180 Grad liegen")
        if self.working_direction_degrees is not None and not math.isfinite(
            self.working_direction_degrees
        ):
            raise ValueError("Die Arbeitsrichtung muss eine endliche Zahl sein")


@dataclass(frozen=True)
class Status:
    learning_time: float  # Sekunden
    distraction: Reason | None  # erst ab der Toleranzschwelle, sonst None
    # Dauer der laufenden Unterbrechung, auch unter der Schwelle; steht während einer Lücke.
    interruption_time: float
    escalation_level: int  # 0 (keine) bis 3
    finished: bool


class Learning:
    """Ein Lernblock ab dem Zeitpunkt start.

    Eine Beobachtung gilt ab ihrem Zeitstempel bis zur nächsten. Aufeinander
    folgende Beobachtungen mit Anlass bilden eine Unterbrechung, auch wenn der
    Anlass wechselt.

    Ist danach der Wert hinter dem Anlass unbekannt, ruht die Unterbrechung:
    Kehrt der Anlass innerhalb von unknown_gap zurück, läuft sie samt Lücke
    weiter. Sonst endet sie dort, wo die Lücke begann. Eine Beobachtung, die
    den Anlass klar verneint, beendet sie sofort.
    """

    def __init__(self, start: float, settings: Settings = Settings()):
        self._settings = settings
        self._start = start
        self._last_time = start
        self._deducted = 0.0  # aus abgeschlossenen Unterbrechungen
        self._interrupted_since: float | None = None
        self._reason: Reason | None = None
        self._unknown_since: float | None = None  # Beginn der Lücke
        self._final: Status | None = None

    def observe(self, observation: Observation) -> Status:
        if self._final:
            raise RuntimeError("Der Lernblock ist beendet")
        now = observation.timestamp
        self._check_time(now)
        if self._gap_expired(now):
            self._end_interruption(self._unknown_since)
        reason = self._classify(observation)
        if reason is not None:
            if self._interrupted_since is None:
                self._interrupted_since = now
            self._reason = reason
            self._unknown_since = None
        elif self._interrupted_since is not None:
            if self._rules_out(observation, self._reason):
                self._end_interruption(self._interruption_end(now))
            elif self._unknown_since is None:
                self._unknown_since = now
        self._last_time = now
        return self.status(now)

    def status(self, now: float) -> Status:
        """Stand zum Zeitpunkt now, ohne etwas zu verändern; nach finish der Endstand."""
        if self._final:
            return self._final
        self._check_time(now)
        duration = 0.0
        deducted = self._deducted
        if self._interrupted_since is not None:
            length = self._interruption_end(now) - self._interrupted_since
            deducted += self._deduction(length)
            if not self._gap_expired(now):
                duration = length
        counts = duration > 0 and duration >= self._settings.tolerance
        return Status(
            learning_time=now - self._start - deducted,
            distraction=self._reason if counts else None,
            interruption_time=duration,
            escalation_level=sum(duration >= step for step in self._settings.escalation),
            finished=False,
        )

    def finish(self, now: float) -> Status:
        """Beendet den Lernblock und liefert den Endstand."""
        if self._final:
            raise RuntimeError("Der Lernblock ist beendet")
        self._check_time(now)
        if self._interrupted_since is not None:
            self._end_interruption(self._interruption_end(now))
        self._final = Status(now - self._start - self._deducted, None, 0.0, 0, finished=True)
        return self._final

    def _interruption_end(self, now: float) -> float:
        """Bis wohin die laufende Unterbrechung belegt ist."""
        return now if self._unknown_since is None else self._unknown_since

    def _gap_expired(self, now: float) -> bool:
        return self._unknown_since is not None and now - self._unknown_since > self._settings.unknown_gap

    def _deduction(self, length: float) -> float:
        return length if length >= self._settings.tolerance else 0.0

    def _end_interruption(self, end: float) -> None:
        self._deducted += self._deduction(end - self._interrupted_since)
        self._interrupted_since = None
        self._reason = None
        self._unknown_since = None

    def _check_time(self, now: float) -> None:
        if not now >= self._last_time:  # weist auch NaN ab
            raise ValueError("Zeitstempel dürfen nicht zurückgehen")

    def _classify(self, observation: Observation) -> Reason | None:
        """Anlass einer Beobachtung; unbekannte Werte sind nie einer."""
        if observation.present is not None and not observation.present:
            return Reason.ABSENT
        if self._head_turned(observation.head_yaw_degrees):
            return Reason.HEAD_TURNED
        if observation.phone_visible:
            return Reason.PHONE
        if observation.eyes_closed and observation.head_upright:
            return Reason.EYES_CLOSED
        if observation.gaze_away:
            return Reason.GAZE_AWAY
        return None

    def _rules_out(self, observation: Observation, reason: Reason) -> bool:
        """Ob die Beobachtung den Anlass klar verneint, statt ihn nur nicht zu kennen."""
        if reason is Reason.ABSENT:
            return observation.present is not None
        if reason is Reason.HEAD_TURNED:
            yaw = observation.head_yaw_degrees
            return yaw is not None and math.isfinite(yaw)
        if reason is Reason.PHONE:
            return observation.phone_visible is not None
        if reason is Reason.EYES_CLOSED:
            closed, upright = observation.eyes_closed, observation.head_upright
            return (closed is not None and not closed) or (upright is not None and not upright)
        return observation.gaze_away is not None

    def _head_turned(self, yaw: float | None) -> bool:
        direction = self._settings.working_direction_degrees
        if yaw is None or direction is None or not math.isfinite(yaw):
            return False
        # Kleinste Winkeldifferenz, damit der Sprung bei +/-180 Grad nicht zählt.
        difference = math.remainder(yaw - direction, 360)
        return abs(difference) > self._settings.head_turn_threshold_degrees
