import dataclasses
import math
import unittest

from clio import Learning, Observation, Reason, Settings


def phone(timestamp):
    return Observation(timestamp, phone_visible=True)


def normal(timestamp):
    return Observation(timestamp)


class ObservationTest(unittest.TestCase):
    def test_contains_the_agreed_fields(self):
        self.assertEqual(
            [field.name for field in dataclasses.fields(Observation)],
            [
                "timestamp",
                "present",
                "head_yaw_degrees",
                "phone_visible",
                "eyes_closed",
                "head_upright",
                "gaze_away",
            ],
        )

    def test_everything_but_the_timestamp_is_unknown_by_default(self):
        values = dataclasses.asdict(Observation(3.0))

        self.assertEqual(values.pop("timestamp"), 3.0)
        self.assertEqual(set(values.values()), {None})


class ToleranceTest(unittest.TestCase):
    def test_interruption_below_tolerance_does_not_count(self):
        learning = Learning(0)
        learning.observe(phone(5))

        running = learning.status(14.999)
        self.assertEqual(running.learning_time, 14.999)
        self.assertIsNone(running.distraction)
        self.assertEqual(running.interruption_time, 14.999 - 5)

        self.assertEqual(learning.observe(normal(14.999)).learning_time, 14.999)
        self.assertEqual(learning.finish(30).learning_time, 30)

    def test_longer_interruption_is_deducted_from_its_beginning(self):
        learning = Learning(0)
        learning.observe(phone(5))

        status = learning.status(15)

        self.assertEqual(status.learning_time, 5)
        self.assertEqual(status.distraction, Reason.PHONE)
        self.assertEqual(status.interruption_time, 10)

    def test_deduction_remains_after_return(self):
        learning = Learning(0)
        learning.observe(phone(5))
        learning.observe(normal(30))

        self.assertEqual(learning.status(40).learning_time, 15)

    def test_separate_interruptions_are_judged_one_by_one(self):
        learning = Learning(0)
        for start, end in ((0, 9), (10, 19), (20, 30), (31, 43)):
            learning.observe(phone(start))
            learning.observe(normal(end))

        self.assertEqual(learning.status(50).learning_time, 50 - 10 - 12)

    def test_changing_reason_does_not_restart_the_interruption(self):
        learning = Learning(0)
        learning.observe(phone(0))
        learning.observe(Observation(6, present=False))

        status = learning.status(10)

        self.assertEqual(status.distraction, Reason.ABSENT)
        self.assertEqual(status.interruption_time, 10)
        self.assertEqual(status.learning_time, 0)

    def test_repeated_observations_do_not_restart_or_double_the_deduction(self):
        learning = Learning(0)
        for second in range(5, 26):
            learning.observe(phone(second))

        self.assertEqual(learning.observe(normal(26)).learning_time, 5)

    def test_finish_deducts_a_running_distraction(self):
        learning = Learning(100)
        learning.observe(phone(105))

        final = learning.finish(125)

        self.assertTrue(final.finished)
        self.assertEqual(final.learning_time, 5)
        self.assertEqual(final.escalation_level, 0)
        self.assertEqual(learning.status(500), final)
        with self.assertRaises(RuntimeError):
            learning.observe(normal(130))
        with self.assertRaises(RuntimeError):
            learning.finish(130)


class EscalationTest(unittest.TestCase):
    def test_levels_at_10_20_and_40_seconds(self):
        learning = Learning(0)
        learning.observe(phone(0))

        for now, level in ((9.999, 0), (10, 1), (19.999, 1), (20, 2), (39.999, 2), (40, 3), (600, 3)):
            with self.subTest(now=now):
                self.assertEqual(learning.status(now).escalation_level, level)

    def test_return_resets_and_the_next_interruption_starts_at_zero(self):
        learning = Learning(0)
        learning.observe(phone(0))

        status = learning.observe(normal(45))
        self.assertEqual(status.escalation_level, 0)
        self.assertEqual(status.interruption_time, 0)
        self.assertIsNone(status.distraction)

        learning.observe(phone(50))
        self.assertEqual(learning.status(59).escalation_level, 0)
        self.assertEqual(learning.status(60).escalation_level, 1)

    def test_absence_uses_the_same_ladder(self):
        learning = Learning(0)
        learning.observe(Observation(0, present=False))

        status = learning.status(40)

        self.assertEqual(status.escalation_level, 3)
        self.assertEqual(status.distraction, Reason.ABSENT)
        self.assertEqual(status.learning_time, 0)

    def test_times_can_be_configured(self):
        learning = Learning(0, Settings(tolerance=2, escalation=(3, 4, 5)))
        learning.observe(phone(10))

        self.assertEqual(learning.status(11.999).learning_time, 11.999)
        self.assertEqual(learning.status(12).learning_time, 10)
        self.assertEqual([learning.status(t).escalation_level for t in (12, 13, 14, 15)], [0, 1, 2, 3])

    def test_contradictory_times_are_rejected(self):
        for settings in (
            {"tolerance": -1},
            {"tolerance": 11},  # Stufe 1 käme vor der Ablenkung
            {"escalation": (20, 10, 40)},
            {"tolerance": 0, "escalation": (0, 1, 2)},
            {"head_turn_threshold_degrees": 181},
            {"working_direction_degrees": math.nan},
        ):
            with self.subTest(settings), self.assertRaises(ValueError):
                Settings(**settings)

    def test_time_must_not_go_backwards(self):
        learning = Learning(0)
        learning.observe(normal(5))

        for call in (lambda: learning.observe(phone(4)), lambda: learning.status(4)):
            with self.assertRaises(ValueError):
                call()
        self.assertEqual(learning.status(30).learning_time, 30)


class ReasonTest(unittest.TestCase):
    def distraction(self, settings=Settings(), **values):
        learning = Learning(0, settings)
        learning.observe(Observation(0, **values))
        return learning.status(10).distraction

    def test_each_detected_behaviour_is_a_distraction(self):
        facing_zero = Settings(working_direction_degrees=0)
        for values, reason in (
            ({"present": False}, Reason.ABSENT),
            ({"head_yaw_degrees": 45}, Reason.HEAD_TURNED),
            ({"head_yaw_degrees": -45}, Reason.HEAD_TURNED),
            ({"phone_visible": True}, Reason.PHONE),
            ({"eyes_closed": True, "head_upright": True}, Reason.EYES_CLOSED),
            ({"gaze_away": True}, Reason.GAZE_AWAY),
        ):
            with self.subTest(values):
                self.assertEqual(self.distraction(facing_zero, **values), reason)

    def test_unknown_values_are_no_distraction(self):
        facing_zero = Settings(working_direction_degrees=0)
        for values in (
            {},
            {"head_yaw_degrees": math.nan},
            {"head_yaw_degrees": math.inf},
            {"eyes_closed": True},  # Kopfhaltung unbekannt
            {"head_upright": True},  # Augen unbekannt
        ):
            with self.subTest(values):
                self.assertIsNone(self.distraction(facing_zero, **values))

    def test_known_reason_counts_although_other_values_are_unknown(self):
        self.assertEqual(self.distraction(present=None, phone_visible=True), Reason.PHONE)

    def test_unknown_values_end_a_running_interruption(self):
        learning = Learning(0)
        learning.observe(phone(0))
        learning.observe(Observation(9))

        self.assertEqual(learning.status(20).learning_time, 20)

    def test_lowered_head_with_closed_eyes_is_no_distraction(self):
        self.assertIsNone(self.distraction(eyes_closed=True, head_upright=False))

    def test_head_turn_is_relative_to_the_working_direction(self):
        facing = Settings(working_direction_degrees=35)

        self.assertIsNone(self.distraction(facing, head_yaw_degrees=35))
        self.assertIsNone(self.distraction(facing, head_yaw_degrees=55))  # genau an der Schwelle
        self.assertEqual(self.distraction(facing, head_yaw_degrees=0), Reason.HEAD_TURNED)

    def test_head_turn_threshold_can_be_configured(self):
        wide = Settings(working_direction_degrees=0, head_turn_threshold_degrees=50)

        self.assertIsNone(self.distraction(wide, head_yaw_degrees=45))

    def test_head_turn_wraps_around_180_degrees(self):
        facing_back = Settings(working_direction_degrees=170)

        self.assertIsNone(self.distraction(facing_back, head_yaw_degrees=-175))

    def test_head_turn_does_not_count_without_a_working_direction(self):
        self.assertIsNone(self.distraction(head_yaw_degrees=90))


if __name__ == "__main__":
    unittest.main()
