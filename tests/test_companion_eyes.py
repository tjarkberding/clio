import unittest
from unittest.mock import Mock

from clio.companion_eyes import SIZE, CompanionEyes, EyePhase
from tests.frames import shown_frames

BLACK = b"\0\0\0"


def colors_of(frame):
    return {tuple(frame[i : i + 3]) for i in range(0, len(frame), 3)}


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
        eyes = CompanionEyes(lambda *frames: shown.append(frames), animated=False)
        for phase in EyePhase:
            eyes.show_phase(phase)
        for phase, frames in zip(EyePhase, shown):
            for frame in frames:
                colors = {frame[index:index+3] for index in range(0, len(frame), 3)}
                self.assertEqual(colors, {BLACK, phase.color})
        eyes.show_phase(EyePhase.ATTENTIVE, (0.8, 0))
        neutral = shown[list(EyePhase).index(EyePhase.ATTENTIVE)]
        for centered, shifted in zip(neutral, shown[-1]):
            self.assertGreater(lit_columns(shifted)[0][0], lit_columns(centered)[0][0])

    def test_neutral_gaze_glides_and_recenters_on_both_displays(self):
        clock = Mock(return_value=0.0)
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames), clock=clock)
        eyes.show_phase(EyePhase.ATTENTIVE)

        for now in (0.05, 0.12, 0.8, 1.0):
            clock.return_value = now
            eyes.show_phase(EyePhase.ATTENTIVE, (1, 0))
        self.assertEqual(len(shown), 4)
        for side in (0, 1):
            edges = [lit_columns(frames[side])[0][0] for frames in shown]
            self.assertEqual(edges, sorted(set(edges)))
            self.assertEqual(edges[-1] - edges[0], 20)

        for now in (1.05, 1.8):
            clock.return_value = now
            eyes.show_phase(EyePhase.ATTENTIVE)
        self.assertNotEqual(shown[-2], shown[0])
        self.assertEqual(shown[-1], shown[0])

    def test_phase_change_squeezes_the_lid_and_expands_the_nova_iris(self):
        clock = Mock(return_value=0.0)
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames), clock=clock)
        eyes.show_phase(EyePhase.CHILL)
        eyes.show_phase(EyePhase.ATTENTIVE)
        self.assertEqual(len(shown), 1)

        for now in (0.1, 0.2, 0.37, 0.7):
            clock.return_value = now
            eyes.show_phase(EyePhase.ATTENTIVE)
        settled_chill, closing, opening, expanded, settled_neutral = shown
        for side in (0, 1):
            self.assertGreater(eye_top(closing[side], 80), eye_top(settled_chill[side], 80))
            self.assertTrue(is_lit(opening[side], 105, 64))
            self.assertFalse(is_lit(expanded[side], 111, 64))
            self.assertTrue(is_lit(settled_neutral[side], 111, 64))

        eyes.show_phase(EyePhase.ANGRY)
        clock.return_value = 1.5
        eyes.show_phase(EyePhase.ANGRY)
        self.assertNotEqual(*shown[-1])
        for frame in shown[-1]:
            at = 3 * (74 * SIZE[0] + 100)
            self.assertEqual(frame[at : at + 3], EyePhase.ANGRY.color)

    def test_angry_lids_angle_towards_the_nose_and_leave_dark_slit_pupils(self):
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames), animated=False)
        for art in ("cat", "pixel", "calm"):
            eyes.set_face_art(art)
            eyes.show_phase(EyePhase.ANGRY)
            left, right = shown[-1]
            self.assertGreater(eye_top(left, 110), eye_top(left, 50) + 10)
            self.assertGreater(eye_top(right, 50), eye_top(right, 110) + 10)
            for frame in (left, right):
                self.assertFalse(is_lit(frame, 80, 70))
                self.assertTrue(is_lit(frame, 88, 70))

    def test_blanking_and_final_chill_frame_take_effect_immediately(self):
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames), clock=lambda: 0.0)
        eyes.show_phase(EyePhase.CHILL)
        eyes.show_phase(EyePhase.ATTENTIVE, immediate=True)
        eyes.show_phase(None, immediate=True)
        self.assertEqual(shown[-1], (bytes(SIZE[0] * SIZE[1] * 3),) * 2)
        eyes.show_phase(EyePhase.ATTENTIVE)
        eyes.show_phase(EyePhase.CHILL, immediate=True)
        self.assertEqual(shown[-1], shown[0])

    def test_looking_away_draws_an_exclamation_or_question_mark_in_both_eyes(self):
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames), animated=False)
        eyes.show_phase(EyePhase.AWAY)
        eyes.show_phase(EyePhase.ANGRY_AWAY)
        for frame in shown[0]:
            self.assertFalse(is_lit(frame, 80, 60))
            self.assertTrue(is_lit(frame, 80, 73))
            self.assertFalse(is_lit(frame, 80, 80))
        for frame in shown[1]:
            self.assertFalse(is_lit(frame, 80, 58))
            self.assertTrue(is_lit(frame, 80, 67))
            self.assertTrue(is_lit(frame, 80, 83))
            self.assertFalse(is_lit(frame, 80, 87))
        eyes.show_phase(EyePhase.DESK_AWAY)
        eyes.show_phase(EyePhase.DESK_ANGRY)
        self.assertEqual(shown[0], shown[2])
        self.assertEqual(shown[1], shown[3])

    def test_boot_blinks_twice_and_disable_ends_on_black(self):
        clock = Mock(return_value=0.0)
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames), clock=clock)
        eyes.show_phase(EyePhase.BOOTING)
        for now in (0.18, 0.35, 0.5, 0.67, 0.8):
            clock.return_value = now
            eyes.show_phase(EyePhase.BOOTING)
        _, open_eye, first_blink, _, second_blink, _ = shown
        self.assertGreater(eye_top(first_blink[0], 80), eye_top(open_eye[0], 80))
        self.assertGreater(eye_top(second_blink[1], 80), eye_top(open_eye[1], 80))
        eyes.show_phase(None)
        clock.return_value = 0.89
        eyes.show_phase(None)
        self.assertGreater(eye_top(shown[-1][0], 80), eye_top(open_eye[0], 80))
        clock.return_value = 0.97
        eyes.show_phase(None)
        self.assertEqual(shown[-1], (bytes(SIZE[0] * SIZE[1] * 3),) * 2)

    def test_voice_thinking_moves_the_highlight_to_each_loading_dot(self):
        clock = Mock(return_value=0.0)
        shown = []
        eyes = CompanionEyes(lambda *frames: shown.append(frames), clock=clock)
        for now in (0, 0.24, 0.46):
            clock.return_value = now
            eyes.show_phase(EyePhase.THINKING)
        self.assertEqual(len(shown), 3)
        for frames, x in zip(shown, (48, 80, 112)):
            for frame in frames:
                self.assertEqual([col for col in (48, 80, 112) if is_lit(frame, col, 50)], [x])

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


    def test_joy_shows_pink_hearts_until_it_ends_but_anger_wins(self):
        shown = []
        eyes = CompanionEyes(lambda left, right: shown.append((left, right)))
        eyes.update(0)
        calm = shown[-1]
        eyes.update(0, joyful=True)
        for frame in shown[-1]:
            self.assertEqual(colors_of(frame), {(0, 0, 0), (255, 105, 180)})
            self.assertTrue(is_lit(frame, 80, 70))
            self.assertFalse(is_lit(frame, 80, 26))  # die Kerbe oben in der Mitte
            self.assertTrue(is_lit(frame, 58, 26))
            self.assertTrue(is_lit(frame, 102, 26))
        eyes.update(0)
        self.assertEqual(shown[-1], calm)
        eyes.update(1, joyful=True)
        self.assertNotIn((255, 105, 180), colors_of(shown[-1][0]))

if __name__ == "__main__":
    unittest.main()
