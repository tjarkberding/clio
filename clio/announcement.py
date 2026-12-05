"""Die Ansage: die zweite Eskalationsstufe. Läuft ohne Lautsprecher und Pi."""

from collections.abc import Sequence
from itertools import cycle
from pathlib import Path

DIRECTORY = Path(__file__).parent / "announcements"  # hier liegen die WAV-Dateien


class Announcement:
    """Spielt beim Erreichen der zweiten Eskalationsstufe eine Ansage aus files.

    speaker bietet play(file), das sofort zurückkehrt, und stop(). Je
    Unterbrechung gibt es eine Ansage, reihum. Fällt die Stufe darunter,
    bricht die laufende Ansage ab.
    """

    def __init__(self, speaker, files: Sequence) -> None:
        self._speaker = speaker
        self._files = cycle(files) if files else None
        self._announced = False

    def update(self, escalation_level: int) -> None:
        due = escalation_level >= 2
        if due == self._announced:
            return
        self._announced = due
        if not due:
            self._speaker.stop()
        elif self._files:
            self._speaker.play(next(self._files))
