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
    # None: Arbeitsrichtung noch nicht festgelegt, Kopfdrehung zählt dann nicht.
    working_direction_degrees: float | None = None
    # Startwert aus dem Vorversuch (docs/experiments/pose-yaw.md), am Aufbau nachstellen.
    head_turn_threshold_degrees: float = 20.0

    def __post_init__(self):
        first, second, third = self.escalation
        if not 0 <= self.tolerance <= first <= second <= third or first <= 0:
            raise ValueError(
                "Erwartet: 0 <= Toleranzschwelle <= Stufe 1 <= Stufe 2 <= Stufe 3, Stufe 1 > 0"
            )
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
    interruption_time: float  # Dauer der laufenden Unterbrechung, auch unter der Schwelle
    escalation_level: int  # 0 (keine) bis 3
    finished: bool


class Learning:
    """Ein Lernblock ab dem Zeitpunkt start.

    Eine Beobachtung gilt ab ihrem Zeitstempel bis zur nächsten. Aufeinander
    folgende Beobachtungen mit Anlass bilden eine Unterbrechung, auch wenn der
    Anlass wechselt.
    """

    def __init__(self, start: float, settings: Settings = Settings()):
        self._settings = settings
        self._start = start
        self._last_time = start
        self._deducted = 0.0  # aus abgeschlossenen Unterbrechungen
        self._interrupted_since: float | None = None
        self._reason: Reason | None = None
        self._final: Status | None = None

    def observe(self, observation: Observation) -> Status:
        if self._final:
            raise RuntimeError("Der Lernblock ist beendet")
        now = observation.timestamp
        self._check_time(now)
        reason = self._classify(observation)
        if reason is None:
            self._end_interruption(now)
        elif self._interrupted_since is None:
            self._interrupted_since = now
        self._reason = reason
        self._last_time = now
        return self.status(now)

    def status(self, now: float) -> Status:
        """Stand zum Zeitpunkt now, ohne etwas zu verändern; nach finish der Endstand."""
        if self._final:
            return self._final
        self._check_time(now)
        duration = 0.0 if self._interrupted_since is None else now - self._interrupted_since
        counts = self._interrupted_since is not None and duration >= self._settings.tolerance
        deducted = self._deducted + (duration if counts else 0.0)
        return Status(
            learning_time=now - self._start - deducted,
            distraction=self._reason if counts else None,
            interruption_time=duration,
            escalation_level=sum(duration >= step for step in self._settings.escalation),
            finished=False,
        )

    def finish(self, now: float) -> Status:
        """Beendet den Lernblock und liefert den Endstand."""
        # Eine leere Beobachtung schließt die laufende Unterbrechung ab.
        end = self.observe(Observation(timestamp=now))
        self._final = Status(end.learning_time, None, 0.0, 0, finished=True)
        return self._final

    def _end_interruption(self, now: float) -> None:
        if self._interrupted_since is None:
            return
        duration = now - self._interrupted_since
        if duration >= self._settings.tolerance:
            self._deducted += duration
        self._interrupted_since = None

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

    def _head_turned(self, yaw: float | None) -> bool:
        direction = self._settings.working_direction_degrees
        if yaw is None or direction is None or not math.isfinite(yaw):
            return False
        # Kleinste Winkeldifferenz, damit der Sprung bei +/-180 Grad nicht zählt.
        difference = math.remainder(yaw - direction, 360)
        return abs(difference) > self._settings.head_turn_threshold_degrees
