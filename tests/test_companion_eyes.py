import unittest

from clio.companion_eyes import SIZE, CompanionEyes, EyePhase
from tests.frames import shown_frames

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
    """Die zusammenhängenden Spaltenbereiche mit Leuchten als (erste, letzte)."""
    width, height = SIZE
    lit = [any(is_lit(frame, x, y) for y in range(height)) for x in range(width)]
    starts = [x for x in range(width) if lit[x] and (x == 0 or not lit[x - 1])]
    ends = [x for x in range(width) if lit[x] and (x == width - 1 or not lit[x + 1])]
    return list(zip(starts, ends))


def eye_edges(frame):
    """Oberkante nahe dem linken und nahe dem rechten Rand des einen Auges."""
    [(first, last)] = lit_columns(frame)
    return eye_top(frame, first + 16), eye_top(frame, last - 16)


class CompanionEyesTest(unittest.TestCase):
    def test_neutral_iris_has_eight_black_kit_nova_petals_on_yellow(self):
        rendered = []
        eyes = CompanionEyes(lambda *frames: rendered.extend(frames))
        for art in ("cat", "pixel", "calm"):
            eyes.set_face_art(art)
            eyes.show_phase(EyePhase.ATTENTIVE)
        self.assertEqual(len(rendered), 6)
        for frame in rendered:
            for dx, dy in ((25, 0), (-25, 0), (0, 25), (0, -25), (17, 17), (17, -17), (-17, 17), (-17, -17)):
                self.assertFalse(is_lit(frame, 80 + dx, 64 + dy))
            for dx, dy in ((21, 9), (-21, 9), (9, -21), (-9, -21)):
                self.assertTrue(is_lit(frame, 80 + dx, 64 + dy))
            self.assertTrue(is_lit(frame, 80 + 34, 64))

    def test_phase_colors_and_following_on_both_displays(self):
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames))
        for phase in EyePhase:
            eyes.show_phase(phase)
        for phase, frames in zip(EyePhase, shown):
            for frame in frames:
                colors = {frame[index:index+3] for index in range(0, len(frame), 3)}
                self.assertEqual(colors, {BLACK, bytes(phase.value)})
        eyes.show_phase(EyePhase.ATTENTIVE, (0.8, 0))
        for centered, shifted in zip(shown[1], shown[-1]):
            self.assertGreater(lit_columns(shifted)[0][0], lit_columns(centered)[0][0])

    def test_each_dashboard_design_redraws_both_eyes_at_the_same_escalation_level(self):
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames))
        eyes.update(0)
        for art in ("cat", "pixel", "calm", "calm"):
            eyes.set_face_art(art)
            eyes.update(0)

        self.assertEqual(len(shown), 4)
        for side in (0, 1):
            self.assertEqual(len({frames[side] for frames in shown}), 4)
        self.assertNotEqual(*shown[1])  # Cat eyebrows mirror one another.

    def test_shows_one_large_calm_eye_per_display_without_escalation(self):
        for frame in shown_frames(0):
            self.assertEqual(len(frame), 160 * 128 * 3)
            [(first, last)] = lit_columns(frame)
            self.assertGreater(last - first, 80)
            left_top, right_top = eye_edges(frame)
            # Ruhig: beide Seiten eines Auges sind oben gleich hoch.
            self.assertAlmostEqual(left_top, right_top, delta=1)

    def test_shows_angry_companion_eyes_from_the_first_escalation_level(self):
        calm = shown_frames(0)
        for level in (1, 2, 3):
            left, right = shown_frames(level)

            self.assertNotEqual((left, right), calm)
            # Böse: Die Lider fallen zur Mitte zwischen den Displays hin ab.
            outer, inner = eye_edges(left)
            self.assertGreater(inner, outer + 20)
            inner, outer = eye_edges(right)
            self.assertGreater(inner, outer + 20)

    def test_return_shows_calm_companion_eyes_again(self):
        shown = []
        companion_eyes = CompanionEyes(lambda *frames: shown.append(frames))
        for level in (0, 1, 0):
            companion_eyes.update(level)

        self.assertEqual(shown, [shown_frames(0), shown_frames(1), shown_frames(0)])

    def test_redraws_only_when_the_mood_changes(self):
        shown = []
        companion_eyes = CompanionEyes(lambda *frames: shown.append(frames))
        for level in (0, 0, 1, 2, 3, 3, 0):
            companion_eyes.update(level)

        self.assertEqual(len(shown), 3)


if __name__ == "__main__":
    unittest.main()
