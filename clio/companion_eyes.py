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
FACE_ART = ("cat", "pixel", "calm")
_CREAM = bytes((255, 216, 169))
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
        self._face_art: str | None = None

    def set_face_art(self, face_art: str) -> None:
        if face_art not in FACE_ART or face_art == self._face_art:
            return
        self._face_art = face_art
        if self._mood is not None:
            self._draw(self._mood)

    def update(self, escalation_level: int) -> None:
        mood = Mood.ANGRY if escalation_level > 0 else Mood.CALM
        if mood is not self._mood:
            self._draw(mood)
            self._mood = mood

    def _draw(self, mood: Mood) -> None:
        # Die Nase liegt zwischen den Displays: rechts vom linken, links vom rechten.
        self._show(_render(mood, 1, self._face_art), _render(mood, -1, self._face_art))


@cache
def _render(mood: Mood, towards_nose: int, face_art: str | None = None) -> bytes:
    width, height = SIZE
    if face_art is None:
        color = bytes(mood.value)
        lit = lambda x, y: _is_lit(x, y, mood, towards_nose)
    else:
        color = bytes(mood.value) if mood is Mood.ANGRY else _CREAM
        lit = lambda x, y: _art_is_lit(x, y, face_art, towards_nose)
    return b"".join(
        color if lit(x - _CENTER_X, y - _CENTER_Y) else _BACKGROUND
        for y in range(height)
        for x in range(width)
    )


def _art_is_lit(dx: int, dy: int, face_art: str, towards_nose: int) -> bool:
    if face_art == "cat":
        brow = abs(dx) <= 46 and abs(dy + 22 - 0.28 * towards_nose * dx) <= 4
        pupil = 0 <= dy <= 39 and abs(dx) <= min(26, 51 - dy)
        return brow or pupil
    if face_art == "pixel":
        outline = (abs(dx) <= 43 and abs(dy) <= 15) or (abs(dx) <= 26 and abs(dy) <= 27)
        return outline and not (abs(dx) < 7 and abs(dy) < 14)
    # Obere Hälfte eines elliptischen Rings, wie im Calm-Vorschaubild.
    return dy <= 14 and (dx / 39) ** 2 + ((dy - 14) / 28) ** 2 <= 1 and (
        (dx / 32) ** 2 + ((dy - 14) / 21) ** 2 >= 1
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
