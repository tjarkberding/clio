"""Die Lerneinheit: Lernblöcke und Pausen im Wechsel, gesteuert durch Befehle.

Wie die Lernlogik je Lernblock liest sie keine Uhr; alle Zeiten kommen von
außen, in Sekunden auf derselben monotonen Zeitachse.
"""

import dataclasses
from dataclasses import dataclass
from enum import Enum

from .learning import Distraction, Learning, Reason, Settings, Status
from .observation import Observation


class Command(Enum):
    """Was Button und Dashboard verlangen können."""

    START = "start"
    END = "end"


class Phase(Enum):
    LEARNING_BLOCK = "learning_block"
    PAUSE = "pause"
    ENDED = "ended"  # keine Lerneinheit läuft, auch vor dem ersten Start


@dataclass(frozen=True)
class UnitStatus:
    phase: Phase
    started_at: float | None  # Beginn der laufenden oder letzten Lerneinheit
    block_time: float  # Zeit aller Lernblöcke bisher, in Sekunden
    learning_time: float  # davon ohne Ablenkung und Abwesenheit
    # Die folgenden drei wie bei Status; außerhalb eines Lernblocks None, 0 und 0.
    distraction: Reason | None = None
    interruption_time: float = 0.0
    escalation_level: int = 0
    working_direction_degrees: float | None = None


class LearningUnit:
    """Führt höchstens eine Lerneinheit zur Zeit.

    Nach Command.START wechseln Lernblock und Pause nach der Uhr der
    Beobachtungen, bis Command.END kommt. Ein Befehl, der nichts ändern würde
    (START während der Lerneinheit, END ohne eine), wird ignoriert.

    Die Arbeitsrichtung wird ab dem Start gemessen und gilt für die ganze
    Lerneinheit. Kam bis zum Ende eines Lernblocks keine zustande, wird im
    nächsten neu gemessen.

    Nicht für mehrere Threads: Befehle und Abfragen gehören in dieselbe Schleife
    wie die Beobachtungen, weil kein Zeitstempel hinter den zuletzt übergebenen
    zurückgehen darf.
    """

    def __init__(self, settings: Settings = Settings()):
        self._settings = settings
        self._last_time = float("-inf")
        self._started_at: float | None = None
        self._block: Learning | None = None  # None: keine Lerneinheit läuft
        # Der zuletzt beobachtete Lernblock der laufenden Lerneinheit.
        self._index = 0
        self._block_start = 0.0
        self._block_end = 0.0
        # Aus den Lernblöcken davor.
        self._deducted = 0.0
        self._timeline: list[Distraction] = []
        # Gilt, solange keine Lerneinheit läuft.
        self._idle_status = UnitStatus(Phase.ENDED, None, 0.0, 0.0)

    def command(self, command: Command, now: float) -> UnitStatus:
        self._advance(now)
        if command is Command.START and self._block is None:
            self._start(now)
        elif command is Command.END and self._block is not None:
            self._end(now)
        return self.status(now)

    def observe(self, observation: Observation) -> UnitStatus:
        """Nimmt eine Beobachtung; in Pausen und ohne Lerneinheit zählt sie nicht."""
        now = observation.timestamp
        self._advance(now)
        if self._block is not None and self._block_start <= now < self._block_end:
            self._block.observe(observation)
        return self.status(now)

    def status(self, now: float) -> UnitStatus:
        """Stand zum Zeitpunkt now, ohne etwas zu verändern."""
        self._check_time(now)
        if self._block is None:
            return self._idle_status
        index = self._block_index(now)
        block_start = self._start_of_block(index)
        block_end = self._end_of_block(index)
        block_time = index * self._settings.block_duration + min(
            now - block_start, self._settings.block_duration
        )
        # Der zuletzt beobachtete Lernblock kann schon vorbei sein.
        observed, deducted_in_observed = self._evaluate(min(now, self._block_end))
        deducted = self._deducted + deducted_in_observed
        live = index == self._index and now < block_end
        return UnitStatus(
            phase=Phase.LEARNING_BLOCK if now < block_end else Phase.PAUSE,
            started_at=self._started_at,
            block_time=block_time,
            learning_time=block_time - deducted,
            distraction=observed.distraction if live else None,
            interruption_time=observed.interruption_time if live else 0.0,
            escalation_level=observed.escalation_level if live else 0,
            working_direction_degrees=observed.working_direction_degrees,
        )

    def timeline(self, now: float) -> list[Distraction]:
        """Die Ablenkungen der laufenden oder letzten Lerneinheit, älteste zuerst."""
        self._check_time(now)
        if self._block is None:
            return list(self._timeline)
        return self._timeline + self._block.timeline(
            min(now, self._block_end), ending=now >= self._block_end
        )

    def _start(self, now: float) -> None:
        self._started_at = now
        self._deducted = 0.0
        self._timeline = []
        self._begin_block(0, self._settings)

    def _end(self, now: float) -> None:
        self._idle_status = dataclasses.replace(
            self.status(now),
            phase=Phase.ENDED,
            distraction=None,
            interruption_time=0.0,
            escalation_level=0,
        )
        self._timeline += self._block.timeline(min(now, self._block_end), ending=True)
        self._block = None

    def _advance(self, now: float) -> None:
        """Schließt den Lernblock ab, wenn now schon in einem späteren liegt."""
        self._check_time(now)
        self._last_time = now
        if self._block is None:
            return
        index = self._block_index(now)
        if index == self._index:
            return
        observed, deducted_in_observed = self._evaluate(self._block_end)
        self._deducted += deducted_in_observed
        self._timeline += self._block.timeline(self._block_end, ending=True)
        settings = self._settings
        if observed.working_direction_degrees is not None:
            settings = dataclasses.replace(
                settings, working_direction_degrees=observed.working_direction_degrees
            )
        self._begin_block(index, settings)

    def _begin_block(self, index: int, settings: Settings) -> None:
        self._index = index
        self._block_start = self._start_of_block(index)
        self._block_end = self._end_of_block(index)
        self._block = Learning(self._block_start, settings)

    def _evaluate(self, time: float) -> tuple[Status, float]:
        """Stand des zuletzt beobachteten Lernblocks zum Zeitpunkt time und sein Abzug."""
        status = self._block.status(time)
        return status, time - self._block_start - status.learning_time

    def _block_index(self, now: float) -> int:
        index = int((now - self._started_at) // self._cycle())
        # Gerundet kann der Beginn dieses Blocks knapp nach now liegen.
        return index - 1 if self._start_of_block(index) > now else index

    def _start_of_block(self, index: int) -> float:
        return self._started_at + index * self._cycle()

    def _end_of_block(self, index: int) -> float:
        return self._start_of_block(index) + self._settings.block_duration

    def _cycle(self) -> float:
        """Ein Lernblock samt der Pause danach."""
        return self._settings.block_duration + self._settings.pause_duration

    def _check_time(self, now: float) -> None:
        if not now >= self._last_time:  # weist auch NaN ab
            raise ValueError("Zeitstempel dürfen nicht zurückgehen")
