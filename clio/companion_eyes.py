"""Die Companion-Augen als Bilder, ein Auge je Display. Läuft ohne Display und Pi."""

from collections.abc import Callable
from enum import Enum
from functools import cache

SIZE = (160, 128)  # Breite, Höhe eines 1,8"-Displays quer


class Mood(Enum):
    """Ausdruck der Companion-Augen; der Wert ist ihre Farbe (RGB)."""

    CALM = (0, 200, 255)
    ANGRY = (255, 40, 0)


_BACKGROUND = bytes((0, 0, 0))
_CENTER_X = 80
_CENTER_Y = 64
_HALF_WIDTH = 56
_HALF_HEIGHT = 50
_CORNER = 30  # Radius der runden Ecken
# Böses Lid: Höhe in der Augenmitte (relativ zur Mitte) und Gefälle zur Nase hin.
_LID_Y = -10
_LID_SLOPE = 0.6


class CompanionEyes:
    """Zeigt die Companion-Augen über show, das je ein RGB-Bild der Größe SIZE
    für das linke und das rechte Display nimmt (von vorn gesehen).

    Ab der ersten Eskalationsstufe sind sie böse, sonst ruhig. Neu gezeichnet
    wird nur, wenn sich der Ausdruck ändert.
    """

    def __init__(self, show: Callable[[bytes, bytes], None]):
        self._show = show
        self._mood: Mood | None = None  # noch nichts gezeigt

    def update(self, escalation_level: int) -> None:
        mood = Mood.ANGRY if escalation_level > 0 else Mood.CALM
        if mood is not self._mood:
            # Die Nase liegt zwischen den Displays: rechts vom linken, links vom rechten.
            self._show(_render(mood, towards_nose=1), _render(mood, towards_nose=-1))
            self._mood = mood


@cache
def _render(mood: Mood, towards_nose: int) -> bytes:
    width, height = SIZE
    color = bytes(mood.value)
    return b"".join(
        color if _is_lit(x - _CENTER_X, y - _CENTER_Y, mood, towards_nose) else _BACKGROUND
        for y in range(height)
        for x in range(width)
    )


def _is_lit(dx: int, dy: int, mood: Mood, towards_nose: int) -> bool:
    if not _in_rounded_rect(dx, dy):
        return False
    return mood is not Mood.ANGRY or dy >= _LID_Y + _LID_SLOPE * towards_nose * dx


def _in_rounded_rect(dx: int, dy: int) -> bool:
    if abs(dx) > _HALF_WIDTH or abs(dy) > _HALF_HEIGHT:
        return False
    corner_x = max(abs(dx) - (_HALF_WIDTH - _CORNER), 0)
    corner_y = max(abs(dy) - (_HALF_HEIGHT - _CORNER), 0)
    return corner_x**2 + corner_y**2 <= _CORNER**2
