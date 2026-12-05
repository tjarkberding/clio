import unittest

from clio.companion_eyes import SIZE, CompanionEyes
from tests.frames import shown_frame

BLACK = b"\0\0\0"


def is_lit(frame, x, y):
    start = 3 * (y * SIZE[0] + x)
    return frame[start : start + 3] != BLACK


def eye_top(frame, x):
    """Oberste leuchtende Zeile in der Spalte x."""
    for y in range(SIZE[1]):
        if is_lit(frame, x, y):
            return y
    raise AssertionError(f"Spalte {x} ist dunkel")


def lit_columns(frame):
    """Die Spaltenbereiche mit Leuchten, je Auge einer, als (erste, letzte)."""
    width, height = SIZE
    lit = [any(is_lit(frame, x, y) for y in range(height)) for x in range(width)]
    starts = [x for x in range(width) if lit[x] and (x == 0 or not lit[x - 1])]
    ends = [x for x in range(width) if lit[x] and (x == width - 1 or not lit[x + 1])]
    return list(zip(starts, ends))


class CompanionEyesTest(unittest.TestCase):
    def test_shows_two_calm_companion_eyes_without_escalation(self):
        frame = shown_frame(0)

        self.assertEqual(len(frame), 160 * 128 * 3)
        eyes = lit_columns(frame)
        self.assertEqual(len(eyes), 2)
        for first, last in eyes:
            # Ruhig: beide Seiten eines Auges sind oben gleich hoch.
            self.assertAlmostEqual(eye_top(frame, first + 8), eye_top(frame, last - 8), delta=1)

    def test_shows_angry_companion_eyes_from_the_first_escalation_level(self):
        calm = shown_frame(0)
        for level in (1, 2, 3):
            frame = shown_frame(level)

            self.assertNotEqual(frame, calm)
            (left_first, left_last), (right_first, right_last) = lit_columns(frame)
            # Böse: Die Lider fallen zur Mitte hin ab.
            self.assertGreater(eye_top(frame, left_last - 8), eye_top(frame, left_first + 8) + 10)
            self.assertGreater(eye_top(frame, right_first + 8), eye_top(frame, right_last - 8) + 10)

    def test_return_shows_calm_companion_eyes_again(self):
        frames = []
        companion_eyes = CompanionEyes(frames.append)
        for level in (0, 1, 0):
            companion_eyes.update(level)

        self.assertEqual(frames, [shown_frame(0), shown_frame(1), shown_frame(0)])

    def test_redraws_only_when_the_mood_changes(self):
        frames = []
        companion_eyes = CompanionEyes(frames.append)
        for level in (0, 0, 1, 2, 3, 3, 0):
            companion_eyes.update(level)

        self.assertEqual(len(frames), 3)


if __name__ == "__main__":
    unittest.main()
