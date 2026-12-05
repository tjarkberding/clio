import unittest

from clio.eyes import SIZE, CompanionEyes

BLACK = b"\0\0\0"


def shown_frame(escalation_level):
    frames = []
    CompanionEyes(frames.append).update(escalation_level)
    return frames[-1]


def eye_top(frame, x):
    """Oberste leuchtende Zeile in der Spalte x."""
    width, height = SIZE
    for y in range(height):
        start = 3 * (y * width + x)
        if frame[start : start + 3] != BLACK:
            return y
    raise AssertionError(f"Spalte {x} ist dunkel")


def lit_columns(frame):
    """Die Spaltenbereiche mit Leuchten, je Auge einer, als (erste, letzte)."""
    width, height = SIZE
    lit = [
        any(frame[3 * (y * width + x) : 3 * (y * width + x) + 3] != BLACK for y in range(height))
        for x in range(width)
    ]
    starts = [x for x in range(width) if lit[x] and (x == 0 or not lit[x - 1])]
    ends = [x for x in range(width) if lit[x] and (x == width - 1 or not lit[x + 1])]
    return list(zip(starts, ends))


class CompanionEyesTest(unittest.TestCase):
    def test_shows_two_calm_eyes_without_escalation(self):
        frame = shown_frame(0)

        self.assertEqual(len(frame), 160 * 128 * 3)
        eyes = lit_columns(frame)
        self.assertEqual(len(eyes), 2)
        for first, last in eyes:
            # Ruhig: beide Seiten eines Auges sind oben gleich hoch.
            self.assertAlmostEqual(eye_top(frame, first + 8), eye_top(frame, last - 8), delta=1)

    def test_shows_angry_eyes_from_the_first_escalation_level(self):
        calm = shown_frame(0)
        for level in (1, 2, 3):
            frame = shown_frame(level)

            self.assertNotEqual(frame, calm)
            (left_first, left_last), (right_first, right_last) = lit_columns(frame)
            # Böse: Die Lider fallen zur Mitte hin ab.
            self.assertGreater(eye_top(frame, left_last - 8), eye_top(frame, left_first + 8) + 10)
            self.assertGreater(eye_top(frame, right_first + 8), eye_top(frame, right_last - 8) + 10)

    def test_return_shows_calm_eyes_again(self):
        frames = []
        eyes = CompanionEyes(frames.append)
        for level in (0, 1, 0):
            eyes.update(level)

        self.assertEqual(frames, [shown_frame(0), shown_frame(1), shown_frame(0)])

    def test_redraws_only_when_the_mood_changes(self):
        frames = []
        eyes = CompanionEyes(frames.append)
        for level in (0, 0, 1, 2, 3, 3, 0):
            eyes.update(level)

        self.assertEqual(len(frames), 3)


if __name__ == "__main__":
    unittest.main()
