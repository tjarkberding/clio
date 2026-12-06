"""Lernlogik: aus Beobachtungen werden Lernzeit, Ablenkung und Eskalationsstufe.

Die Lernlogik liest keine Uhr; alle Zeiten kommen von außen, in Sekunden auf
derselben monotonen Zeitachse. Dieses Modul bildet einen Lernblock ab, die
ganze Lerneinheit mit Pausen steht in learning_unit.py.
"""

import math
import statistics
from dataclasses import dataclass
from enum import Enum

from .observation import Observation

# Weniger Werte als so viele ergeben keine Arbeitsrichtung.
MIN_DIRECTION_VALUES = 5
# So viele weggedrehte Bilder vor dem Verlust des Gesichts zeigen ein Wegdrehen.
MIN_TURNED_BEFORE_LOSS = 2


class Reason(Enum):
    """Anlass; treffen mehrere zu, wird der zuerst genannte gemeldet."""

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
    # None: Die Lernlogik misst die Arbeitsrichtung zu Beginn selbst.
    working_direction_degrees: float | None = None
    working_direction_duration: float = 3.0  # Sekunden je Messung
    block_duration: float = 25 * 60  # Sekunden je Lernblock
    pause_duration: float = 5 * 60  # Sekunden je Pause
    # Startwert, am Pi mit dem Gesichtsmodell geprüft (#7); am Aufbau nachstellen.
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
        if not 0 < self.working_direction_duration < math.inf:  # weist auch NaN ab
            raise ValueError("Die Messung der Arbeitsrichtung braucht eine positive Dauer")
        if not (0 < self.block_duration < math.inf and 0 <= self.pause_duration < math.inf):
            raise ValueError("Erwartet: Lernblock > 0 s, Pause >= 0 s")


@dataclass(frozen=True)
class Distraction:
    """Ein Eintrag der Zeitleiste; auch eine Abwesenheit steht so darin."""

    start: float
    end: float | None  # None: läuft noch
    reason: Reason  # der Anlass, der am längsten gemeldet wurde


@dataclass(frozen=True)
class Status:
    learning_time: float  # Sekunden
    distraction: Reason | None  # erst ab der Toleranzschwelle, sonst None
    # Dauer der laufenden Unterbrechung, auch unter der Schwelle; steht während einer Lücke.
    interruption_time: float
    escalation_level: int  # 0 (keine) bis 3
    finished: bool
    # None: wird noch gemessen, Kopfdrehung zählt solange nicht.
    working_direction_degrees: float | None


class Learning:
    """Ein Lernblock ab dem Zeitpunkt start.

    Eine Beobachtung gilt ab ihrem Zeitstempel bis zur nächsten. Aufeinander
    folgende Beobachtungen mit Anlass bilden eine Unterbrechung, auch wenn der
    Anlass wechselt.

    Ein erkannter Anlass bleibt offen, bis eine Beobachtung ihn klar verneint.
    Wird keiner mehr erkannt und sind alle offenen verneint, endet die
    Unterbrechung sofort. Ist bei einem offenen nur der Wert unbekannt, ruht
    sie: Wird innerhalb von unknown_gap wieder ein Anlass erkannt, läuft sie
    samt Lücke weiter. Sonst endet sie dort, wo die Lücke begann.

    Während eine Geste gezeigt wird, beginnt keine neue Unterbrechung.

    Ausnahme beim Kopf: Ist die Kopfdrehung unbekannt, während die Person da
    ist, gilt der Kopf als weggedreht, wenn er es zuletzt war oder die letzten
    Bilder vor dem Verlust des Gesichts es zeigen. Wer so weit dreht, dass kein
    Gesicht mehr erkannt wird, bleibt so abgelenkt, bis wieder eine Kopfdrehung
    in Arbeitsrichtung vorliegt (ADR 0006).

    Ohne vorgegebene Arbeitsrichtung wird sie ab start gemessen: der Median der
    Kopfdrehung über working_direction_duration. War die Kopfdrehung dabei in
    weniger als der Hälfte der Beobachtungen oder weniger als
    MIN_DIRECTION_VALUES Mal bekannt, beginnt die Messung von vorn.
    """

    def __init__(self, start: float, settings: Settings = Settings()):
        self._settings = settings
        self._start = start
        self._last_time = start
        self._deducted = 0.0  # aus abgeschlossenen Unterbrechungen
        self._interrupted_since: float | None = None
        self._reason: Reason | None = None  # der gemeldete Anlass
        self._open: set[Reason] = set()  # erkannt und seither nicht verneint
        self._head_was_turned = False  # bei der letzten bekannten Kopfdrehung
        self._unknown_since: float | None = None  # Beginn der Lücke
        # Wechsel des erkannten Anlasses in der laufenden Unterbrechung: (ab wann, Anlass).
        self._reason_changes: list[tuple[float, Reason]] = []
        self._distractions: list[Distraction] = []  # abgeschlossene
        self._final: Status | None = None
        self._direction = settings.working_direction_degrees
        self._measuring_since = start
        self._measured: list[float | None] = []  # Kopfdrehung je Beobachtung

    def observe(self, observation: Observation) -> Status:
        if self._final:
            raise RuntimeError("Der Lernblock ist beendet")
        now = observation.timestamp
        self._check_time(now)
        if self._gap_expired(now):
            self._end_interruption(self._unknown_since)
        if self._direction is None:
            self._measure_direction(now, observation.head_yaw_degrees)
        verdicts = self._judge(observation)
        self._keep_head_turned(verdicts, observation.head_yaws_before_loss_degrees)
        detected = [reason for reason, verdict in verdicts.items() if verdict]
        # Die Hände einer Geste können das Gesicht verdecken.
        if observation.gesture_shown and self._interrupted_since is None:
            detected = []
        self._open = {r for r in self._open if verdicts[r] is not False} | set(detected)
        if detected:
            if self._interrupted_since is None:
                self._interrupted_since = now
            self._reason = detected[0]
            self._unknown_since = None
            if not self._reason_changes or self._reason_changes[-1][1] != self._reason:
                self._reason_changes.append((now, self._reason))
        elif self._interrupted_since is not None:
            if not self._open:
                self._end_interruption(self._interruption_end(now))
            else:
                self._reason = next(r for r in Reason if r in self._open)
                if self._unknown_since is None:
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
        return Status(
            learning_time=now - self._start - deducted,
            distraction=self._reason if self._counts(duration) else None,
            interruption_time=duration,
            escalation_level=sum(duration >= step for step in self._settings.escalation),
            finished=False,
            working_direction_degrees=self._direction,
        )

    def timeline(self, now: float, ending: bool = False) -> list[Distraction]:
        """Alle Ablenkungen bis zum Zeitpunkt now, ohne etwas zu verändern.

        ending: so, als endete der Lernblock bei now; nichts läuft dann noch.
        """
        if not self._final:
            self._check_time(now)
        timeline = list(self._distractions)
        if self._interrupted_since is not None:
            end = self._interruption_end(now)
            if self._counts(end - self._interrupted_since):
                running = not (ending or self._gap_expired(now))
                timeline.append(self._distraction(None if running else end, end))
        return timeline

    def finish(self, now: float) -> Status:
        """Beendet den Lernblock und liefert den Endstand."""
        if self._final:
            raise RuntimeError("Der Lernblock ist beendet")
        self._check_time(now)
        if self._interrupted_since is not None:
            self._end_interruption(self._interruption_end(now))
        self._final = Status(
            now - self._start - self._deducted,
            None,
            0.0,
            0,
            finished=True,
            working_direction_degrees=self._direction,
        )
        return self._final

    def _keep_head_turned(
        self, verdicts: dict[Reason, bool | None], before_loss: tuple[float, ...] | None
    ) -> None:
        """Ein weggedrehter Kopf bleibt es, solange die Person da und er nicht zu sehen ist."""
        head = verdicts[Reason.HEAD_TURNED]
        if head is not None:
            self._head_was_turned = head
        elif verdicts[Reason.ABSENT] is False:
            turned = sum(self._head_turned(yaw) is True for yaw in before_loss or ())
            if turned >= MIN_TURNED_BEFORE_LOSS:
                self._head_was_turned = True
            if self._head_was_turned:
                verdicts[Reason.HEAD_TURNED] = True

    def _measure_direction(self, now: float, yaw: float | None) -> None:
        """Sammelt die Kopfdrehung und legt nach Ablauf der Messung die Richtung fest."""
        if now - self._measuring_since >= self._settings.working_direction_duration:
            known = [value for value in self._measured if value is not None]
            if len(known) >= MIN_DIRECTION_VALUES and 2 * len(known) >= len(self._measured):
                self._direction = _median_degrees(known)
                return
            self._measuring_since = now
            self._measured = []
        usable = yaw is not None and math.isfinite(yaw)
        self._measured.append(float(yaw) if usable else None)

    def _interruption_end(self, now: float) -> float:
        """Bis wohin die laufende Unterbrechung belegt ist."""
        return now if self._unknown_since is None else self._unknown_since

    def _gap_expired(self, now: float) -> bool:
        return self._unknown_since is not None and now - self._unknown_since > self._settings.unknown_gap

    def _deduction(self, length: float) -> float:
        return length if self._counts(length) else 0.0

    def _counts(self, length: float) -> bool:
        """Ob eine so lange Unterbrechung eine Ablenkung oder Abwesenheit ist."""
        return length > 0 and length >= self._settings.tolerance

    def _distraction(self, end: float | None, until: float) -> Distraction:
        """Der Eintrag zur laufenden Unterbrechung, die bis until belegt ist."""
        durations = dict.fromkeys(Reason, 0.0)  # bei Gleichstand gilt die Reihenfolge von Reason
        ends = [since for since, _ in self._reason_changes[1:]] + [until]
        for (since, reason), next_change in zip(self._reason_changes, ends):
            durations[reason] += next_change - since
        return Distraction(self._interrupted_since, end, max(durations, key=durations.get))

    def _end_interruption(self, end: float) -> None:
        self._deducted += self._deduction(end - self._interrupted_since)
        if self._counts(end - self._interrupted_since):
            self._distractions.append(self._distraction(end, end))
        self._reason_changes.clear()
        self._interrupted_since = None
        self._reason = None
        self._open.clear()
        self._unknown_since = None

    def _check_time(self, now: float) -> None:
        if not now >= self._last_time:  # weist auch NaN ab
            raise ValueError("Zeitstempel dürfen nicht zurückgehen")

    def _judge(self, observation: Observation) -> dict[Reason, bool | None]:
        """Je Anlass: erkannt (True), verneint (False) oder unbekannt (None).

        Die Einträge stehen in der Reihenfolge von Reason.
        """
        present = _known(observation.present)
        closed = _known(observation.eyes_closed)
        upright = _known(observation.head_upright)
        if closed is False or upright is False:
            eyes = False
        elif closed is None or upright is None:
            eyes = None
        else:
            eyes = True
        return {
            Reason.ABSENT: None if present is None else not present,
            Reason.HEAD_TURNED: self._head_turned(observation.head_yaw_degrees),
            Reason.PHONE: _known(observation.phone_visible),
            Reason.EYES_CLOSED: eyes,
            Reason.GAZE_AWAY: _known(observation.gaze_away),
        }

    def _head_turned(self, yaw: float | None) -> bool | None:
        return head_turned(yaw, self._direction, self._settings.head_turn_threshold_degrees)


def head_turned(yaw: float | None, direction: float | None, threshold: float) -> bool | None:
    if yaw is None or direction is None or not math.isfinite(yaw):
        return None
    # Kleinste Winkeldifferenz, damit der Sprung bei +/-180 Grad nicht zählt.
    return abs(math.remainder(yaw - direction, 360)) > threshold


def _median_degrees(angles: list[float]) -> float:
    """Median von Winkeln, auch über den Sprung bei +/-180 Grad hinweg."""
    first = angles[0]
    offset = statistics.median(math.remainder(a - first, 360) for a in angles)
    return math.remainder(first + offset, 360)


def _known(value) -> bool | None:
    """Macht aus bool-artigen Werten (z. B. von NumPy) echte bool; None bleibt."""
    return None if value is None else bool(value)
