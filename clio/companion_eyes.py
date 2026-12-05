"""Die Companion-Augen als Bild. Läuft ohne Display und Pi."""

from collections.abc import Callable
from enum import Enum
from functools import cache

SIZE = (160, 128)  # Breite, Höhe: das 1,8"-Display quer


class Mood(Enum):
    """Ausdruck der Companion-Augen; der Wert ist ihre Farbe (RGB)."""

    CALM = (0, 200, 255)
    ANGRY = (255, 40, 0)


_BACKGROUND = bytes((0, 0, 0))
_CENTERS = (44, 116)  # x je Auge, links zuerst
_CENTER_Y = 64
_HALF_WIDTH = 24
_HALF_HEIGHT = 34
_CORNER = 14  # Radius der runden Ecken
# Böses Lid: Höhe in der Augenmitte (relativ zur Mitte) und Gefälle zur Nase hin.
_LID_Y = -8
_LID_SLOPE = 0.8


class CompanionEyes:
    """Zeigt die Companion-Augen über show, das ein RGB-Bild der Größe SIZE nimmt.

    Ab der ersten Eskalationsstufe sind sie böse, sonst ruhig. Neu gezeichnet
    wird nur, wenn sich der Ausdruck ändert.
    """

    def __init__(self, show: Callable[[bytes], None]):
        self._show = show
        self._mood: Mood | None = None  # noch nichts gezeigt

    def update(self, escalation_level: int) -> None:
        mood = Mood.ANGRY if escalation_level > 0 else Mood.CALM
        if mood is not self._mood:
            self._show(_render(mood))
            self._mood = mood


@cache
def _render(mood: Mood) -> bytes:
    width, height = SIZE
    color = bytes(mood.value)
    return b"".join(
        color if _is_lit(x, y, mood) else _BACKGROUND for y in range(height) for x in range(width)
    )


def _is_lit(x: int, y: int, mood: Mood) -> bool:
    dy = y - _CENTER_Y
    for center, towards_nose in zip(_CENTERS, (1, -1)):
        dx = x - center
        if _in_rounded_rect(dx, dy):
            return mood is not Mood.ANGRY or dy >= _LID_Y + _LID_SLOPE * towards_nose * dx
    return False


def _in_rounded_rect(dx: int, dy: int) -> bool:
    if abs(dx) > _HALF_WIDTH or abs(dy) > _HALF_HEIGHT:
        return False
    corner_x = max(abs(dx) - (_HALF_WIDTH - _CORNER), 0)
    corner_y = max(abs(dy) - (_HALF_HEIGHT - _CORNER), 0)
    return corner_x**2 + corner_y**2 <= _CORNER**2
