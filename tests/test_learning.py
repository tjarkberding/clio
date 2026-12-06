import dataclasses
import math
import unittest

from clio import Learning, Observation, Reason, Settings


def phone(timestamp):
    return Observation(timestamp, phone_visible=True)


def normal(timestamp):
    return Observation(
        timestamp,
        present=True,
        head_yaw_degrees=0,
        phone_visible=False,
        eyes_closed=False,
        head_upright=True,
        gaze_away=False,
    )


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
                "gesture_shown",
                "head_yaws_before_loss_degrees",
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
            {"unknown_gap": -1},
            {"unknown_gap": math.nan},
            {"working_direction_degrees": math.nan},
            {"working_direction_duration": 0},
            {"working_direction_duration": math.nan},
            {"working_direction_duration": math.inf},
            {"block_duration": 0},
            {"block_duration": math.inf},
            {"pause_duration": -1},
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

    def test_head_turn_does_not_count_before_the_working_direction_is_set(self):
        self.assertIsNone(self.distraction(head_yaw_degrees=90))

class WorkingDirectionTest(unittest.TestCase):
    def feed(self, learning, start, yaws, step=0.25):
        """Eine Beobachtung je Wert, im Abstand step; liefert den letzten Stand."""
        for index, yaw in enumerate(yaws):
            status = learning.observe(Observation(start + index * step, head_yaw_degrees=yaw))
        return status

    def test_is_the_median_of_the_first_three_seconds(self):
        learning = Learning(0)

        before = self.feed(learning, 0, [30] * 8 + [90] * 4)  # bis 2,75 s
        after = learning.observe(Observation(3, head_yaw_degrees=30))

        self.assertIsNone(before.working_direction_degrees)
        self.assertEqual(after.working_direction_degrees, 30)

    def test_head_turn_counts_relative_to_the_measured_direction(self):
        learning = Learning(0)
        self.feed(learning, 0, [30] * 13)

        learning.observe(Observation(5, head_yaw_degrees=30))
        learning.observe(Observation(6, head_yaw_degrees=0))

        self.assertEqual(learning.status(16).distraction, Reason.HEAD_TURNED)
        self.assertEqual(learning.status(16).learning_time, 6)

    def test_nothing_counts_as_head_turn_while_measuring(self):
        learning = Learning(0)

        status = self.feed(learning, 0, [0] * 6 + [90] * 6)

        self.assertEqual(status.interruption_time, 0)

    def test_other_reasons_count_while_measuring(self):
        learning = Learning(0)
        learning.observe(phone(0))

        self.assertEqual(learning.status(10).distraction, Reason.PHONE)

    def test_measures_again_if_the_head_was_mostly_unknown(self):
        learning = Learning(0)
        self.feed(learning, 0, [50] * 5 + [None] * 7)

        again = self.feed(learning, 3, [20] * 12)
        self.assertIsNone(again.working_direction_degrees)

        done = learning.observe(Observation(6, head_yaw_degrees=20))
        self.assertEqual(done.working_direction_degrees, 20)

    def test_a_few_values_are_not_enough(self):
        learning = Learning(0)
        self.feed(learning, 0, [20] * 4, step=0.5)

        status = learning.observe(Observation(3, head_yaw_degrees=20))

        self.assertIsNone(status.working_direction_degrees)

    def test_unusable_values_are_ignored(self):
        learning = Learning(0)
        self.feed(learning, 0, [math.nan, math.inf, None] + [20] * 9)

        status = learning.observe(Observation(3))

        self.assertEqual(status.working_direction_degrees, 20)

    def test_median_wraps_around_180_degrees(self):
        learning = Learning(0)
        self.feed(learning, 0, [178, -178, 180, 179, -179] * 2)

        status = learning.observe(Observation(3))

        self.assertAlmostEqual(abs(status.working_direction_degrees), 180)

    def test_is_kept_for_the_rest_of_the_block(self):
        learning = Learning(0)
        self.feed(learning, 0, [0] * 13)

        status = self.feed(learning, 4, [60] * 40)

        self.assertEqual(status.working_direction_degrees, 0)
        self.assertEqual(learning.finish(20).working_direction_degrees, 0)

    def test_a_given_direction_is_not_measured_again(self):
        learning = Learning(0, Settings(working_direction_degrees=35))

        status = self.feed(learning, 0, [0] * 13)

        self.assertEqual(status.working_direction_degrees, 35)

    def test_duration_can_be_configured(self):
        learning = Learning(0, Settings(working_direction_duration=2))

        status = self.feed(learning, 0, [20] * 9)

        self.assertEqual(status.working_direction_degrees, 20)


class UnknownGapTest(unittest.TestCase):
    def test_short_gaps_do_not_end_a_running_interruption(self):
        learning = Learning(0)
        for second in range(61):
            visible = None if second % 9 == 8 else True
            learning.observe(Observation(second, phone_visible=visible))

        status = learning.status(60)

        self.assertEqual(status.escalation_level, 3)
        self.assertEqual(status.learning_time, 0)

    def test_nothing_escalates_while_the_value_is_unknown(self):
        learning = Learning(0)
        learning.observe(phone(0))
        learning.observe(Observation(9))

        status = learning.status(11)

        self.assertEqual(status.interruption_time, 9)
        self.assertEqual(status.escalation_level, 0)
        self.assertEqual(status.learning_time, 11)

        resumed = learning.observe(phone(11))
        self.assertEqual(resumed.escalation_level, 1)
        self.assertEqual(resumed.learning_time, 0)

    def test_long_gap_ends_the_interruption_where_it_began(self):
        learning = Learning(0)
        learning.observe(phone(0))
        learning.observe(Observation(15))

        status = learning.status(17.001)
        self.assertEqual(status.escalation_level, 0)
        self.assertIsNone(status.distraction)
        self.assertEqual(status.learning_time, 17.001 - 15)

        again = learning.observe(phone(20))
        self.assertEqual(again.interruption_time, 0)
        self.assertEqual(again.learning_time, 5)

    def test_clear_observation_after_a_gap_resets_at_once(self):
        learning = Learning(0)
        learning.observe(phone(0))
        learning.observe(Observation(15))

        status = learning.observe(normal(16))

        self.assertEqual(status.escalation_level, 0)
        self.assertEqual(status.interruption_time, 0)
        self.assertEqual(status.learning_time, 1)

    def test_only_the_value_behind_the_current_reason_matters(self):
        facing_zero = Settings(working_direction_degrees=0)
        for running, unknown, clear in (
            ({"present": False}, {}, {"present": True}),
            ({"head_yaw_degrees": 45}, {"present": True}, {"head_yaw_degrees": 0}),
            ({"phone_visible": True}, {"present": True}, {"phone_visible": False}),
            ({"eyes_closed": True, "head_upright": True}, {"eyes_closed": True}, {"head_upright": False}),
            ({"gaze_away": True}, {"present": True}, {"gaze_away": False}),
        ):
            for values, interruption_time in ((unknown, 5), (clear, 0)):
                with self.subTest(running=running, then=values):
                    learning = Learning(0, facing_zero)
                    learning.observe(Observation(0, **running))
                    status = learning.observe(Observation(5, **values))
                    self.assertEqual(status.interruption_time, interruption_time)

    def test_every_detected_reason_must_be_ruled_out_before_the_reset(self):
        facing_zero = Settings(working_direction_degrees=0)
        learning = Learning(0, facing_zero)
        learning.observe(Observation(0, head_yaw_degrees=45, phone_visible=True))

        paused = learning.observe(Observation(16, head_yaw_degrees=0))  # Handy unbekannt
        self.assertEqual(paused.escalation_level, 1)
        self.assertEqual(paused.distraction, Reason.PHONE)

        resumed = learning.observe(phone(17))
        self.assertEqual(resumed.interruption_time, 17)
        self.assertEqual(resumed.learning_time, 0)

    def test_an_earlier_reason_stays_open_while_another_one_takes_over(self):
        learning = Learning(0)
        learning.observe(phone(0))
        learning.observe(Observation(5, present=False))  # Handy unbekannt

        status = learning.observe(Observation(6, present=True))

        self.assertEqual(status.interruption_time, 6)

    def test_finish_does_not_count_a_trailing_gap(self):
        learning = Learning(0)
        learning.observe(phone(0))
        learning.observe(Observation(15))

        self.assertEqual(learning.finish(16).learning_time, 1)

    def test_gap_can_be_configured(self):
        learning = Learning(0, Settings(unknown_gap=5))
        learning.observe(phone(0))
        learning.observe(Observation(8))

        self.assertEqual(learning.observe(phone(13)).interruption_time, 13)


if __name__ == "__main__":
    unittest.main()
