"""Das Pausen-Coaching einer Pause: wann welcher Clip fällig ist.

Alle Zeiten sind ganze Sekunden und kommen von außen. Ob der Clip dann zu hören
ist, entscheidet das Dashboard.
"""

import random

SUGGESTIONS = ("break-stretch", "break-water", "break-eyes")
LONG_BREAK = "long-break"
ENDING = "break-ending"
STAND_UP = "break-stand-up"
CUES = (*SUGGESTIONS, LONG_BREAK, ENDING, STAND_UP)

WARNING_SECONDS = 60
SHORT_WARNING_SECONDS = 10  # Demo-Modus
SECONDS_BEFORE_WARNING = 30  # kürzere Pausen bekommen keine Vorwarnung
AWAY_SECONDS = 3  # länger weg heißt aufgestanden
REPORT_GAP_SECONDS = 5  # länger ohne Meldung heißt unbekannt
LATE_SECONDS = 5  # später ist ein zeitgebundener Hinweis überholt


class BreakCoaching:
    """Jeder Hinweis wird höchstens einmal fällig."""

    def __init__(self, started: int, duration: int, long_break: bool, short_times: bool = False):
        self._started = started
        self._end = started + duration
        self._half = started + duration / 2
        self._long = long_break
        warning = SHORT_WARNING_SECONDS if short_times else WARNING_SECONDS
        self._warning = (self._end - warning
                         if duration >= warning + SECONDS_BEFORE_WARNING else None)
        self._suggested = False
        self._nudged = False
        self._seated = True  # seit Pausenbeginn nicht aufgestanden
        self._seen: int | None = None
        self._away_since: int | None = None

    def see(self, present: bool | None, now: int) -> None:
        """Eine Meldung des Companion während der Pause."""
        if now - (self._started if self._seen is None else self._seen) > REPORT_GAP_SECONDS:
            self._seated = False
        if self._away_since is not None and now - self._away_since > AWAY_SECONDS:
            self._seated = False
        self._seen = now
        if present:
            self._away_since = None
        elif self._away_since is None:
            self._away_since = now

    def due(self, now: int, away: bool, previous: str | None) -> str | None:
        """Der nächste fällige Clip; er gilt damit als erledigt.

        away: Der Companion sieht gerade niemanden. previous: der letzte Vorschlag.
        """
        if not self._suggested:
            self._suggested = True
            if not away and now - self._started <= LATE_SECONDS:
                if self._long:
                    return LONG_BREAK
                return random.choice([cue for cue in SUGGESTIONS if cue != previous])
        if self._warning is not None and now >= self._warning:
            late = now - self._warning > LATE_SECONDS
            self._warning = None
            if not late:
                return ENDING
        if not self._nudged and now >= self._half:
            self._nudged = True
            if self._stayed(now):
                return STAND_UP
        return None

    def resume(self) -> None:
        """Nach einem Neustart mitten in der Pause: Beginn und Anwesenheit sind verpasst."""
        self._suggested = True
        self._seated = False

    def _stayed(self, now: int) -> bool:
        return (self._seated and self._seen is not None
                and now - self._seen <= REPORT_GAP_SECONDS
                and (self._away_since is None or now - self._away_since <= AWAY_SECONDS))
