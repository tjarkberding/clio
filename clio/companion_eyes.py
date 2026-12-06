"""Die Companion-Augen als Bilder, ein Auge je Display. Läuft ohne Display und Pi."""

from collections.abc import Callable
from enum import Enum
from functools import cache
from math import exp, pi, sin
from time import monotonic, sleep

SIZE = (160, 128)  # Breite, Höhe eines 1,8"-Displays quer


class Mood(Enum):
    """Ausdruck der Companion-Augen; der Wert ist ihre Farbe (RGB)."""

    CALM = (0, 200, 255)
    ANGRY = (255, 40, 0)
    HEART = (255, 105, 180)

class EyePhase(Enum):
    BOOTING = "booting"
    CHILL = "chill"
    ATTENTIVE = "attentive"
    AWAY = "away"
    DESK_AWAY = "desk_away"
    ANGRY = "angry"
    ANGRY_AWAY = "angry_away"
    DESK_ANGRY = "desk_angry"
    SATISFIED = "satisfied"
    COMPLETE = "complete"
    HEART = "heart"
    LISTENING = "voice_listening"
    THINKING = "voice_thinking"
    SPEAKING = "voice_speaking"
    SPEAKING_GENTLE = "voice_speaking_gentle"
    SPEAKING_BRIGHT = "voice_speaking_bright"

    @property
    def color(self) -> bytes:
        if self in (EyePhase.ATTENTIVE, EyePhase.AWAY, EyePhase.DESK_AWAY, EyePhase.THINKING):
            return bytes((255, 203, 54))
        if self in (EyePhase.ANGRY, EyePhase.ANGRY_AWAY, EyePhase.DESK_ANGRY):
            return bytes((243, 71, 74))
        if self is EyePhase.HEART:
            return bytes(Mood.HEART.value)
        if self is EyePhase.LISTENING:
            return bytes((100, 221, 181))
        if self is EyePhase.SPEAKING_GENTLE:
            return bytes((148, 220, 166))
        return bytes((136, 223, 101))


_BACKGROUND = bytes((0, 0, 0))
FACE_ART = ("cat", "pixel", "calm")
_CREAM = bytes((255, 216, 169))
_CENTER_X = 80
_CENTER_Y = 64
_IRIS_RADIUS = 29
_CLOSE_SECONDS = 0.14
_OPEN_SECONDS = 0.28
_IRIS_SECONDS = 0.46
_CLOSED = 0.18
_QUESTION_MARK = (
    "  #####  ",
    " ####### ",
    "###   ###",
    "      ###",
    "     ### ",
    "    ###  ",
    "   ###   ",
    "   ###   ",
    "         ",
    "   ###   ",
    "   ###   ",
)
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

    Im Dashboard-Modus treibt jedes Kamerabild die Animation weiter.
    Neu gezeichnet wird nur, wenn sich das sichtbare Bild ändert.
    """

    def __init__(self, show: Callable[[bytes, bytes], None], *, animated=True, clock=monotonic):
        self._show = show
        self._animated = animated
        self._clock = clock
        self._mood: Mood | None = None  # noch nichts gezeigt
        self._face_art: str | None = None
        self._presentation: tuple[EyePhase | None, int, int, float, int, int] | None = None
        self._phase: EyePhase | None = None
        self._phase_started = 0.0
        self._transition_started: float | None = None
        self._transition_from: tuple[EyePhase | None, float, int] = (None, 1, _IRIS_RADIUS)
        self._last_frame: float | None = None
        self._gaze = (0.0, 0.0)

    def set_face_art(self, face_art: str) -> None:
        if face_art not in FACE_ART or face_art == self._face_art:
            return
        self._face_art = face_art
        if self._presentation is not None:
            self._draw_phase(*self._presentation)
        elif self._mood is not None:
            self._draw(self._mood)

    def update(self, escalation_level: int, joyful: bool = False) -> None:
        mood = Mood.ANGRY if escalation_level > 0 else Mood.HEART if joyful else Mood.CALM
        if mood is not self._mood:
            self._draw(mood)
            self._mood = mood

    def _draw(self, mood: Mood) -> None:
        # Die Nase liegt zwischen den Displays: rechts vom linken, links vom rechten.
        self._show(_render(mood, 1, self._face_art), _render(mood, -1, self._face_art))

    def show_phase(self, phase: EyePhase | None, position=None, *, immediate=False) -> None:
        now = self._clock()
        x, y = position if phase in (EyePhase.ATTENTIVE, EyePhase.AWAY) and position else (0, 0)
        target = (20 * max(-1, min(1, x)), 12 * max(-1, min(1, y)))
        previous = self._presentation[0] if self._presentation else None
        animate = self._animated and not immediate and previous is not None
        if not animate:
            self._transition_started = None
            self._gaze = target if self._animated else tuple(4 * round(axis / 4) for axis in target)
        elif self._last_frame is not None:
            weight = 1 - exp(-(now - self._last_frame) / 0.11)
            self._gaze = tuple(current + (end - current) * weight for current, end in zip(self._gaze, target))
            if phase is not self._phase:
                _, _, _, opening, radius, _ = self._presentation
                self._transition_from = previous, opening, radius
                self._transition_started = now
        if phase is not self._phase:
            self._phase_started = now
            self._phase = phase
        self._last_frame = now
        visible, opening, radius = self._eye_pose(now)
        frame = 0
        if self._animated and not immediate and visible is phase:
            elapsed = now - self._phase_started
            opening *= _expression_opening(phase, elapsed)
            if phase is EyePhase.THINKING:
                frame = int(elapsed / 0.22) % 3
        elif visible is EyePhase.THINKING and self._presentation:
            frame = self._presentation[-1]
        presentation = visible, *(round(axis) for axis in self._gaze), round(opening, 2), radius, frame
        if presentation != self._presentation:
            self._draw_phase(*presentation)
            self._presentation = presentation

    def close(self) -> None:
        if self._animated and self._presentation and self._presentation[0] is not None:
            for _ in range(4):
                self.show_phase(None)
                sleep(_CLOSE_SECONDS / 4)
        self.show_phase(None, immediate=True)

    def _eye_pose(self, now: float) -> tuple[EyePhase | None, float, int]:
        if self._transition_started is None:
            return self._phase, 1, _IRIS_RADIUS
        elapsed = now - self._transition_started
        previous, opening, radius = self._transition_from
        if elapsed < _CLOSE_SECONDS:
            return previous, _mix(opening, _CLOSED, elapsed / _CLOSE_SECONDS), radius
        if self._phase is None:
            self._transition_started = None
            return None, 1, _IRIS_RADIUS
        elapsed -= _CLOSE_SECONDS
        peak = 0.23
        if self._phase is EyePhase.ATTENTIVE and elapsed < _IRIS_SECONDS:
            radius = round(_mix(16, 32, elapsed / peak) if elapsed < peak
                           else _mix(32, _IRIS_RADIUS, (elapsed - peak) / (_IRIS_SECONDS - peak)))
        else:
            radius = _IRIS_RADIUS
        if elapsed >= (_IRIS_SECONDS if self._phase is EyePhase.ATTENTIVE else _OPEN_SECONDS):
            self._transition_started = None
        return self._phase, _mix(_CLOSED, 1, min(1, elapsed / _OPEN_SECONDS)), radius

    def _draw_phase(self, phase: EyePhase | None, x: int, y: int, opening: float, radius: int, frame: int) -> None:
        art = self._face_art or "cat"
        self._show(*(_place_eye(_render_phase(phase, art, side, radius, frame), x, y, opening) for side in (1, -1)))


def _mix(start: float, end: float, progress: float) -> float:
    return start + (end - start) * progress ** 2 * (3 - 2 * progress)


def _expression_opening(phase: EyePhase | None, elapsed: float) -> float:
    if phase is EyePhase.BOOTING:
        if elapsed < 0.18:
            return _mix(_CLOSED, 1, elapsed / 0.18)
        blink = (elapsed - 0.23) % 0.32 if 0.23 <= elapsed < 0.87 else 1
    elif phase is EyePhase.CHILL:
        blink = (elapsed - 1) % 8 if elapsed >= 1 else 1
    elif phase is EyePhase.COMPLETE:
        blink = elapsed - 0.45
    elif phase is EyePhase.SPEAKING:
        return 0.86 + 0.14 * sin(pi * elapsed / 0.52) ** 2
    elif phase is EyePhase.SPEAKING_GENTLE:
        return 0.91 + 0.09 * sin(pi * elapsed / 0.9) ** 2
    elif phase is EyePhase.SPEAKING_BRIGHT:
        return 0.9 + 0.18 * sin(pi * elapsed / 0.4) ** 2
    else:
        return 1
    return 1 - 0.8 * sin(pi * blink / 0.24) ** 2 if 0 <= blink < 0.24 else 1


@cache
def _phase_shape(phase: EyePhase | None, art: str, side: int) -> bytes:
    width, height = SIZE
    if phase is None:
        return _BACKGROUND * (width * height)
    color = phase.color
    return b"".join(
        color if _phase_is_lit(x - _CENTER_X, y - _CENTER_Y, phase, art, side) else _BACKGROUND
        for y in range(height) for x in range(width)
    )


def _render_phase(phase: EyePhase | None, art: str, side: int, radius: int, frame: int) -> bytes:
    if phase is EyePhase.ATTENTIVE:
        return _neutral_eye(art, radius)
    if phase is EyePhase.THINKING:
        return _thinking_dots(frame)
    return _phase_shape(phase, art, side)


@cache
def _thinking_dots(active: int) -> bytes:
    width, height = SIZE
    pixels = bytearray(width * height * 3)
    color = EyePhase.THINKING.color
    for index, center in enumerate((48, 80, 112)):
        radius = 11 if index == active else 6
        y_center = 59 if index == active else 65
        for dy in range(-radius, radius + 1):
            half_span = int((radius ** 2 - dy ** 2) ** 0.5)
            first = 3 * ((y_center + dy) * width + center - half_span)
            pixels[first:first + (2 * half_span + 1) * 3] = color * (2 * half_span + 1)
    return bytes(pixels)


@cache
def _neutral_eye(art: str, radius: int) -> bytes:
    pixels = bytearray(_phase_shape(EyePhase.ATTENTIVE, art, 1))
    for y in range(-radius, radius + 1):
        row = (_CENTER_Y + y) * SIZE[0] + _CENTER_X
        for x in range(-radius, radius + 1):
            if _kit_nova_iris(x, y, radius):
                offset = 3 * (row + x)
                pixels[offset : offset + 3] = _BACKGROUND
    return bytes(pixels)


def _phase_is_lit(x: int, y: int, phase: EyePhase, art: str, side: int) -> bool:
    if phase in (EyePhase.ANGRY, EyePhase.ANGRY_AWAY, EyePhase.DESK_ANGRY):
        if phase is EyePhase.ANGRY:
            pupil = (x / 4) ** 2 + ((y - 6) / 13) ** 2 <= 1
        else:
            row, col = (y + 6) // 3, (x + 13) // 3
            pupil = 0 <= row < len(_QUESTION_MARK) and 0 <= col < 9 and _QUESTION_MARK[row][col] == "#"
        return not pupil and _angry_eye(x, y, art, side)
    if phase is EyePhase.HEART:
        return _heart_is_lit(x, y)
    if phase is EyePhase.CHILL:
        if art == "cat":
            return (x / 53) ** 2 + ((y + 10 - (x / 16) ** 2) / 9) ** 2 <= 1
        if art == "calm":
            return (x / 46) ** 2 + ((y + 11 - (x / 18) ** 2) / 10) ** 2 <= 1
        return _art_is_lit(x, y + 3, art, side)
    if phase in (EyePhase.AWAY, EyePhase.DESK_AWAY) and (
        (abs(x) <= 5 and -21 <= y <= 5) or x * x + (y - 15) ** 2 <= 32
    ):
        return False
    if phase in (EyePhase.SATISFIED, EyePhase.COMPLETE, EyePhase.SPEAKING):
        return (x / 52) ** 2 + ((y + 14 - 22 * (x / 52) ** 2) / 11) ** 2 <= 1
    if phase is EyePhase.SPEAKING_GENTLE:
        return (x / 49) ** 2 + ((y + 8 - 13 * (x / 49) ** 2) / 7) ** 2 <= 1
    if phase is EyePhase.SPEAKING_BRIGHT:
        return (x / 55) ** 2 + ((y + 18 - 31 * (x / 55) ** 2) / 15) ** 2 <= 1
    if phase is EyePhase.LISTENING and (x / 10) ** 2 + ((y + 3) / 18) ** 2 <= 1:
        return False
    if art == "pixel":
        return _stepped_eye(x, y, 55, 40)
    width, height = (56, 42) if art == "cat" else (51, 37)
    return (x / width) ** 2 + (y / height) ** 2 <= 1


def _angry_eye(x: int, y: int, art: str, side: int) -> bool:
    # Das obere Lid fällt zur Nase hin ab.
    if art == "pixel":
        outline = _stepped_eye(x, y + 7, 51, 35)
        lid = -29 + 9 * ((side * x + 51) // 25)
    else:
        width, height = (54, 38) if art == "cat" else (49, 34)
        outline = (x / width) ** 2 + ((y + 8) / height) ** 2 <= 1
        lid = -17 + 0.4 * side * x
    return outline and y >= lid


def _stepped_eye(x: int, y: int, width: int, height: int) -> bool:
    return (abs(x) <= width and abs(y) <= height - 10) or (abs(x) <= width - 12 and abs(y) <= height)


def _kit_nova_iris(x: int, y: int, radius: int) -> bool:
    # Eight teardrops share a center. Match the cap and tangent in kit-nova-iris.svg.
    if x * x + y * y > radius ** 2:
        return False
    major, minor = sorted((abs(x) / radius, abs(y) / radius), reverse=True)

    def petal(along: float, across: float) -> bool:
        return (along <= 0.75 and across <= along * 0.2582) or (along - 0.8) ** 2 + across ** 2 <= 0.04

    return petal(major, minor) or petal((major + minor) * _INV_SQRT_2, (major - minor) * _INV_SQRT_2)


def _place_eye(frame: bytes, x: int, y: int, opening: float) -> bytes:
    if not (x or y) and opening == 1:
        return frame
    width, height = SIZE
    stride = width * 3
    padding = _BACKGROUND * abs(x)
    rows = []
    for row in range(height):
        source = _CENTER_Y + round((row - y - _CENTER_Y) / opening)
        if not 0 <= source < height:
            rows.append(_BACKGROUND * width)
        else:
            pixels = frame[source * stride : (source + 1) * stride]
            rows.append(padding + pixels[:stride - len(padding)] if x >= 0 else pixels[len(padding):] + padding)
    return b"".join(rows)


@cache
def _render(mood: Mood, towards_nose: int, face_art: str | None = None) -> bytes:
    width, height = SIZE
    if mood is Mood.HEART:
        color = bytes(mood.value)
        lit = _heart_is_lit
    elif face_art is None:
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


def _heart_is_lit(dx: int, dy: int) -> bool:
    # Herzkurve (x² + y² − 1)³ ≤ x²y³, y nach oben; für alle Gesichter dieselbe.
    x, y = dx / 44, (6 - dy) / 40
    return (x * x + y * y - 1) ** 3 <= x * x * y ** 3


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
