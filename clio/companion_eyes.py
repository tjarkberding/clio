"""Die Companion-Augen als Bilder, ein Auge je Display. Läuft ohne Display und Pi."""

from collections.abc import Callable
from enum import Enum
from functools import cache

SIZE = (160, 128)  # Breite, Höhe eines 1,8"-Displays quer


class Mood(Enum):
    """Ausdruck der Companion-Augen; der Wert ist ihre Farbe (RGB)."""

    CALM = (0, 200, 255)
    ANGRY = (255, 40, 0)

class EyePhase(Enum):
    CHILL = (184, 238, 158)
    ATTENTIVE = (244, 204, 114)
    ANGRY = (233, 111, 101)


_BACKGROUND = bytes((0, 0, 0))
FACE_ART = ("cat", "pixel", "calm")
_CREAM = bytes((255, 216, 169))
_CENTER_X = 80
_CENTER_Y = 64
_IRIS_RADIUS = 29
_INV_SQRT_2 = 2 ** -0.5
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
        self._presentation: tuple[EyePhase | None, int, int] | None = None

    def set_face_art(self, face_art: str) -> None:
        if face_art not in FACE_ART or face_art == self._face_art:
            return
        self._face_art = face_art
        if self._presentation is not None:
            self._draw_phase(*self._presentation)
        elif self._mood is not None:
            self._draw(self._mood)

    def update(self, escalation_level: int) -> None:
        mood = Mood.ANGRY if escalation_level > 0 else Mood.CALM
        if mood is not self._mood:
            self._draw(mood)
            self._mood = mood

    def _draw(self, mood: Mood) -> None:
        # Die Nase liegt zwischen den Displays: rechts vom linken, links vom rechten.
        self._show(_render(mood, 1, self._face_art), _render(mood, -1, self._face_art))

    def show_phase(self, phase: EyePhase | None, position=None) -> None:
        x, y = position if phase is EyePhase.ATTENTIVE and position else (0, 0)
        presentation = phase, 4 * round(x * 5), 4 * round(y * 3)
        if presentation != self._presentation:
            self._draw_phase(*presentation)
            self._presentation = presentation

    def _draw_phase(self, phase: EyePhase | None, x: int, y: int) -> None:
        art = self._face_art or "cat"
        self._show(*(_shift(_render_phase(phase, art, side), x, y) for side in (1, -1)))


@cache
def _render_phase(phase: EyePhase | None, art: str, side: int) -> bytes:
    width, height = SIZE
    if phase is None:
        return _BACKGROUND * (width * height)
    color = bytes(phase.value)
    return b"".join(
        color if _phase_is_lit(x - _CENTER_X, y - _CENTER_Y, phase, art, side) else _BACKGROUND
        for y in range(height) for x in range(width)
    )


def _phase_is_lit(x: int, y: int, phase: EyePhase, art: str, side: int) -> bool:
    if phase is EyePhase.ANGRY:
        brow = abs(x) <= 46 and abs(y + 21 - 0.30 * side * x) <= 4
        return brow or (y >= -5 and _art_is_lit(x, y - 10, art, side))
    if phase is EyePhase.CHILL:
        if art == "cat":
            return (x / 53) ** 2 + ((y + 10 - (x / 16) ** 2) / 9) ** 2 <= 1
        if art == "calm":
            return (x / 46) ** 2 + ((y + 11 - (x / 18) ** 2) / 10) ** 2 <= 1
        return _art_is_lit(x, y + 3, art, side)
    if _kit_nova_iris(x, y):
        return True
    if art == "pixel":
        return _stepped_eye(x, y, 55, 40) and not _stepped_eye(x, y, 51, 36)
    width, height = (56, 42) if art == "cat" else (51, 37)
    return (x / width) ** 2 + (y / height) ** 2 <= 1 < (x / (width - 3)) ** 2 + (y / (height - 3)) ** 2


def _stepped_eye(x: int, y: int, width: int, height: int) -> bool:
    return (abs(x) <= width and abs(y) <= height - 10) or (abs(x) <= width - 12 and abs(y) <= height)


def _kit_nova_iris(x: int, y: int) -> bool:
    # Eight teardrops share a center. Match the cap and tangent in kit-nova-iris.svg.
    if x * x + y * y > _IRIS_RADIUS ** 2:
        return False
    major, minor = sorted((abs(x) / _IRIS_RADIUS, abs(y) / _IRIS_RADIUS), reverse=True)

    def petal(along: float, across: float) -> bool:
        return (along <= 0.75 and across <= along * 0.2582) or (along - 0.8) ** 2 + across ** 2 <= 0.04

    return petal(major, minor) or petal((major + minor) * _INV_SQRT_2, (major - minor) * _INV_SQRT_2)


def _shift(frame: bytes, x: int, y: int) -> bytes:
    if not (x or y):
        return frame
    width, height = SIZE
    stride = width * 3
    padding = _BACKGROUND * abs(x)
    rows = []
    for row in range(height):
        source = row - y
        if not 0 <= source < height:
            rows.append(_BACKGROUND * width)
        else:
            pixels = frame[source * stride : (source + 1) * stride]
            rows.append(padding + pixels[:stride - len(padding)] if x >= 0 else pixels[len(padding):] + padding)
    return b"".join(rows)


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
