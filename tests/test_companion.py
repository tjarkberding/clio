import unittest

from clio.companion import Companion
from clio.console_companion_eyes import ConsoleCompanionEyes
from clio.learning import Reason, Settings
from clio.learning_unit import Command, Phase

FPS = 15
DESK = 5.0  # rohe Kopfdrehung beim Blick in die Arbeitsrichtung
AWAY = 50.0
OPEN = 0.1  # Lidschlusswert des Gesichtsmodells
SHUT = 0.8
UPRIGHT = 0.0  # Grad gesenkt
LOWERED = 35.0


class Scene:
    """Spielt Kamerabilder mit simulierter Zeit ab."""

    def __init__(self, settings=Settings(), **thresholds):
        self.companion_eyes = ConsoleCompanionEyes(write=lambda line: None)
        self.companion = Companion(self.companion_eyes, settings, **thresholds)
        self.companion.command(Command.START, 0.0)
        self.frames = 0
        self.status = None
        self.was_angry = False

    def play(self, seconds, yaw, present=True, lids=None, lowered=None, phone=None, heart=None, thumb=None):
        for _ in range(round(seconds * FPS)):
            self.status = self.companion.frame(
                self.frames / FPS, present, yaw, lids, lowered, phone, heart, thumb_found=thumb
            )
            self.was_angry = self.was_angry or self.companion_eyes.angry
            self.frames += 1


class CompanionTest(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.scene.play(4, DESK)  # die ersten 3 s legen die Arbeitsrichtung fest

    def test_turning_away_for_more_than_ten_seconds_makes_the_companion_eyes_angry(self):
        self.scene.play(9.5, AWAY)
        self.assertFalse(self.scene.companion_eyes.angry)

        self.scene.play(1.5, AWAY)
        self.assertTrue(self.scene.companion_eyes.angry)

    def test_turning_back_calms_the_companion_eyes(self):
        self.scene.play(12, AWAY)
        self.scene.play(0.5, DESK)

        self.assertFalse(self.scene.companion_eyes.angry)

    def test_lowered_head_alone_does_nothing(self):
        # Gesenkter Kopf: Drehung auf dem Pi etwa -4 Grad neben geradeaus.
        self.scene.play(30, DESK - 4)
        # Ganz tief gesenkt: kein Gesicht mehr, Drehung unbekannt.
        self.scene.play(30, None)

        self.assertFalse(self.scene.was_angry)
        # Nichts abgezogen: Lernzeit ist die Zeit bis zum letzten Bild.
        self.assertEqual(self.scene.status.learning_time, (self.scene.frames - 1) / FPS)

    def test_single_outliers_do_not_trigger(self):
        for _ in range(20):
            self.scene.play(1, DESK)
            self.scene.play(1 / FPS, AWAY)

        self.assertFalse(self.scene.was_angry)
        self.assertEqual(self.scene.status.interruption_time, 0)

    def test_single_outliers_do_not_calm_angry_companion_eyes(self):
        self.scene.play(12, AWAY)
        self.scene.play(1 / FPS, DESK)
        self.scene.play(1, AWAY)

        self.assertTrue(self.scene.companion_eyes.angry)

    def test_turning_so_far_that_the_face_is_lost_makes_the_companion_eyes_angry(self):
        self.scene.play(1, AWAY)
        self.scene.play(10, None)

        self.assertTrue(self.scene.companion_eyes.angry)

    def test_lost_face_stays_turned_until_it_reappears_in_the_working_direction(self):
        self.scene.play(1, AWAY)
        self.scene.play(30, None)
        self.assertTrue(self.scene.companion_eyes.angry)

        self.scene.play(0.5, DESK)
        self.assertFalse(self.scene.companion_eyes.angry)
        self.assertEqual(self.scene.status.interruption_time, 0)

    def test_flickering_presence_does_not_forget_the_turned_head(self):
        self.scene.play(1, AWAY)
        for _ in range(4):
            self.scene.play(3, None)  # länger als die erlaubte Lücke
            self.scene.play(0.2, None, present=False)

        self.assertTrue(self.scene.companion_eyes.angry)

    def test_face_lost_after_turning_back_does_nothing(self):
        self.scene.play(1, AWAY)
        self.scene.play(1, DESK)
        self.scene.play(30, None)

        self.assertFalse(self.scene.was_angry)

    def test_lost_face_without_anyone_present_is_not_a_turned_head(self):
        self.scene.play(1, AWAY)
        self.scene.play(30, None, present=None)

        self.assertFalse(self.scene.was_angry)

    def test_quick_turn_that_loses_the_face_at_once_makes_the_companion_eyes_angry(self):
        # Zügig über die Schulter: nur zwei weggedrehte Bilder, dann kein Gesicht mehr.
        self.scene.play(2 / FPS, AWAY)
        self.scene.play(11, None)

        self.assertTrue(self.scene.companion_eyes.angry)

    def test_two_of_the_last_five_frames_with_a_face_are_enough(self):
        # Das Gesicht flackert beim Wegdrehen: weggedrehte Bilder nicht direkt nacheinander.
        for yaw in (AWAY, DESK, DESK, DESK, AWAY):
            self.scene.play(1 / FPS, yaw)
        self.scene.play(11, None)

        self.assertTrue(self.scene.companion_eyes.angry)

    def test_a_single_outlier_before_the_face_is_lost_does_nothing(self):
        self.scene.play(1 / FPS, AWAY)
        self.scene.play(30, None)

        self.assertFalse(self.scene.was_angry)

    def test_leaving_counts_as_absence_after_ten_seconds_from_the_beginning(self):
        left = self.scene.frames / FPS
        self.scene.play(9.5, None, present=False)
        self.assertIsNone(self.scene.status.distraction)

        self.scene.play(1.5, None, present=False)
        self.assertEqual(self.scene.status.distraction, Reason.ABSENT)
        self.assertTrue(self.scene.companion_eyes.angry)
        self.assertAlmostEqual(self.scene.status.learning_time, left)

    def test_returning_resets_the_ladder(self):
        self.scene.play(45, None, present=False)
        self.assertEqual(self.scene.status.escalation_level, 3)

        self.scene.play(0.5, DESK)
        self.assertEqual(self.scene.status.escalation_level, 0)
        self.assertIsNone(self.scene.status.distraction)
        self.assertFalse(self.scene.companion_eyes.angry)

    def test_finishing_calms_the_companion_eyes(self):
        self.scene.play(12, AWAY)
        self.scene.companion.command(Command.END, self.scene.frames / FPS)

        self.assertFalse(self.scene.companion_eyes.angry)

    def test_closed_eyes_with_upright_head_make_the_companion_eyes_angry(self):
        self.scene.play(9.5, DESK, lids=SHUT, lowered=UPRIGHT)
        self.assertFalse(self.scene.companion_eyes.angry)

        self.scene.play(1.5, DESK, lids=SHUT, lowered=UPRIGHT)
        self.assertTrue(self.scene.companion_eyes.angry)
        self.assertEqual(self.scene.status.distraction, Reason.EYES_CLOSED)

    def test_normal_blinking_does_nothing(self):
        for _ in range(20):
            self.scene.play(3, DESK, lids=OPEN, lowered=UPRIGHT)
            self.scene.play(0.3, DESK, lids=SHUT, lowered=UPRIGHT)

        self.assertFalse(self.scene.was_angry)
        self.assertEqual(self.scene.status.learning_time, (self.scene.frames - 1) / FPS)

    def test_reading_with_lowered_head_does_nothing(self):
        # Beim Blick nach unten wirken die Lider für das Modell geschlossen.
        self.scene.play(30, DESK, lids=SHUT, lowered=LOWERED)

        self.assertFalse(self.scene.was_angry)
        self.assertEqual(self.scene.status.interruption_time, 0)

    def test_single_open_frames_do_not_reset_closed_eyes(self):
        for _ in range(11):
            self.scene.play(1, DESK, lids=SHUT, lowered=UPRIGHT)
            self.scene.play(1 / FPS, DESK, lids=OPEN, lowered=UPRIGHT)

        self.assertTrue(self.scene.companion_eyes.angry)

    def test_opening_the_eyes_calms_the_companion_eyes(self):
        self.scene.play(12, DESK, lids=SHUT, lowered=UPRIGHT)
        self.scene.play(0.5, DESK, lids=OPEN, lowered=UPRIGHT)

        self.assertFalse(self.scene.companion_eyes.angry)
        self.assertEqual(self.scene.status.interruption_time, 0)

    def test_the_pause_calms_the_companion_eyes_and_counts_nothing(self):
        scene = Scene(Settings(block_duration=20, pause_duration=10))
        scene.play(20, DESK, present=False)
        self.assertTrue(scene.companion_eyes.angry)

        scene.play(9, None, present=False)

        self.assertEqual(scene.status.phase, Phase.PAUSE)
        self.assertFalse(scene.companion_eyes.angry)
        self.assertEqual(scene.status.escalation_level, 0)

    def test_the_timeline_names_the_distraction(self):
        turned = self.scene.frames / FPS
        self.scene.play(12, AWAY)
        self.scene.play(1, DESK)

        (distraction,) = self.scene.companion.timeline(self.scene.frames / FPS)

        self.assertEqual(distraction.reason, Reason.HEAD_TURNED)
        self.assertAlmostEqual(distraction.start, turned, delta=0.5)

    def test_eye_thresholds_can_be_configured(self):
        scene = Scene(min_closed_score=0.9)
        scene.play(15, DESK, lids=SHUT, lowered=UPRIGHT)

        self.assertFalse(scene.was_angry)

    def test_the_threshold_for_a_lowered_head_can_be_configured(self):
        scene = Scene(max_lowered_degrees=40)
        scene.play(15, DESK, lids=SHUT, lowered=LOWERED)

        self.assertTrue(scene.was_angry)

    def test_status_can_be_read_between_frames(self):
        status = self.scene.companion.status(30)

        self.assertEqual(status.phase, Phase.LEARNING_BLOCK)
        self.assertEqual(status.block_time, 30)

    def test_a_visible_phone_counts_as_distraction_after_ten_seconds(self):
        appeared = self.scene.frames / FPS
        self.scene.play(9.5, DESK, phone=True)
        self.assertIsNone(self.scene.status.distraction)

        self.scene.play(1.5, DESK, phone=True)
        self.assertEqual(self.scene.status.distraction, Reason.PHONE)
        self.assertTrue(self.scene.companion_eyes.angry)
        self.assertAlmostEqual(self.scene.status.learning_time, appeared)

    def test_a_flickering_detection_still_counts_the_phone(self):
        # Das Handy liegt still, die Objekterkennung sieht es nur ab und zu.
        for _ in range(15):
            self.scene.play(0.2, DESK, phone=True)
            self.scene.play(0.6, DESK, phone=False)

        self.assertEqual(self.scene.status.distraction, Reason.PHONE)

    def test_removing_the_phone_calms_the_companion_eyes(self):
        appeared = self.scene.frames / FPS
        self.scene.play(12, DESK, phone=True)
        removed = self.scene.frames / FPS
        self.scene.play(2.5, DESK, phone=False)

        self.assertFalse(self.scene.companion_eyes.angry)
        self.assertEqual(self.scene.status.interruption_time, 0)
        # Abgezogen wird nur die Zeit, in der das Handy da war.
        now = (self.scene.frames - 1) / FPS
        self.assertAlmostEqual(self.scene.status.learning_time, now - (removed - appeared))

    def test_a_phone_visible_just_under_ten_seconds_does_not_count(self):
        self.scene.play(9.5, DESK, phone=True)
        self.scene.play(5, DESK, phone=False)

        self.assertFalse(self.scene.was_angry)
        self.assertEqual(self.scene.status.learning_time, (self.scene.frames - 1) / FPS)

    def test_a_detection_gap_of_over_a_second_does_not_restart_the_count(self):
        self.scene.play(6, DESK, phone=True)
        self.scene.play(1.5, DESK, phone=False)
        self.scene.play(4, DESK, phone=True)

        self.assertEqual(self.scene.status.distraction, Reason.PHONE)

    def test_frames_without_a_phone_search_do_not_end_the_interruption(self):
        # Die Objekterkennung läuft nur auf jedem fünften Bild.
        for _ in range(12 * FPS // 5):
            self.scene.play(1 / FPS, DESK, phone=True)
            self.scene.play(4 / FPS, DESK, phone=None)

        self.assertEqual(self.scene.status.distraction, Reason.PHONE)

    def test_a_single_false_find_does_nothing(self):
        self.scene.play(1 / FPS, DESK, phone=True)
        self.scene.play(30, DESK, phone=False)

        self.assertFalse(self.scene.was_angry)
        self.assertEqual(self.scene.status.interruption_time, 0)


class ThumbsUpTest(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.scene.play(4, DESK)

    def appease(self):
        self.scene.play(12, AWAY)
        self.assertTrue(self.scene.companion.is_angry)
        self.scene.play(1.5, AWAY, thumb=True)

    def test_a_held_thumbs_up_silences_the_rest_of_the_interruption(self):
        self.appease()
        self.assertFalse(self.scene.companion_eyes.angry)
        self.assertFalse(self.scene.companion.is_angry)

        self.scene.was_angry = False
        self.scene.play(40, AWAY, thumb=False)  # über alle Eskalationsstufen hinweg
        self.assertFalse(self.scene.was_angry)

    def test_the_next_interruption_makes_the_companion_complain_again(self):
        self.appease()
        self.scene.play(2, DESK, thumb=False)
        self.scene.play(12, AWAY, thumb=False)

        self.assertTrue(self.scene.companion.is_angry)

    def test_leaving_after_a_thumbs_up_makes_the_companion_complain_again(self):
        self.appease()
        self.scene.play(12, None, present=False, thumb=False)

        self.assertTrue(self.scene.companion.is_angry)
        self.assertTrue(self.scene.companion_eyes.angry)

    def test_the_distraction_still_counts(self):
        plain = Scene()
        plain.play(4, DESK)
        plain.play(30, AWAY)
        self.appease()
        self.scene.play(16.5, AWAY)

        self.assertEqual(self.scene.status.learning_time, plain.status.learning_time)
        self.assertEqual(self.scene.status.escalation_level, plain.status.escalation_level)

    def test_a_short_thumbs_up_does_nothing(self):
        self.scene.play(12, AWAY)
        self.scene.play(0.7, AWAY, thumb=True)
        self.scene.play(2, AWAY, thumb=False)

        self.assertTrue(self.scene.companion.is_angry)

    def test_a_thumbs_up_before_the_companion_complains_does_not_count(self):
        self.scene.play(3, AWAY, thumb=True)
        # Die Unterbrechung beginnt erst, wenn der Daumen weg ist.
        self.scene.play(11, AWAY, thumb=False)

        self.assertTrue(self.scene.companion.is_angry)

    def test_no_new_interruption_begins_while_the_thumb_is_shown(self):
        self.scene.play(20, None, present=False, thumb=True)

        self.assertEqual(self.scene.status.interruption_time, 0)


class HeartTest(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.scene.play(4, DESK)

    def test_a_held_heart_pleases_the_companion(self):
        self.scene.play(1.5, DESK, heart=True)

        self.assertTrue(self.scene.companion_eyes.joyful)
        self.scene.play(4, DESK, heart=False)
        self.assertFalse(self.scene.companion_eyes.joyful)

    def test_no_new_interruption_begins_while_the_heart_is_shown(self):
        # Die Hände verdecken das Gesicht; die Person scheint weg zu sein.
        self.scene.play(20, None, present=False, heart=True)

        self.assertEqual(self.scene.status.interruption_time, 0)
        self.assertAlmostEqual(self.scene.status.learning_time, self.scene.status.block_time)

    def test_a_short_interruption_does_not_stop_the_joy(self):
        self.scene.play(1, AWAY)
        self.scene.play(1.5, AWAY, heart=True)

        self.assertTrue(self.scene.companion_eyes.joyful)
        self.assertGreater(self.scene.status.interruption_time, 2)

    def test_the_heart_does_nothing_once_the_tolerance_is_exceeded(self):
        self.scene.play(12, AWAY)
        self.scene.play(2, AWAY, heart=True)

        self.assertFalse(self.scene.companion_eyes.joyful)
        self.assertTrue(self.scene.companion_eyes.angry)

    def test_the_heart_also_works_in_the_pause_but_not_after_the_end(self):
        scene = Scene(Settings(block_duration=10, pause_duration=100))
        scene.play(12, DESK)
        scene.play(1.5, DESK, heart=True)
        self.assertEqual(scene.status.phase, Phase.PAUSE)
        self.assertTrue(scene.companion_eyes.joyful)

        scene = Scene()
        scene.companion.command(Command.END, 0.0)
        scene.play(2, DESK, heart=True)
        self.assertFalse(scene.companion_eyes.joyful)


if __name__ == "__main__":
    unittest.main()
