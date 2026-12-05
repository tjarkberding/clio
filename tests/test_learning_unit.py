import unittest

from clio import Command, Distraction, LearningUnit, Observation, Phase, Reason, Settings

# Lernblock 100 s, Pause 20 s; die Leiter bleibt bei 10, 20 und 40 s.
SHORT = Settings(block_duration=100, pause_duration=20)


def phone(timestamp):
    return Observation(timestamp, present=True, phone_visible=True)


def normal(timestamp):
    return Observation(timestamp, present=True, phone_visible=False)


def started(at=0.0, settings=SHORT):
    unit = LearningUnit(settings)
    unit.command(Command.START, at)
    return unit


class CommandTest(unittest.TestCase):
    def test_nothing_runs_before_the_start(self):
        unit = LearningUnit(SHORT)

        status = unit.observe(phone(50))

        self.assertEqual(status.phase, Phase.ENDED)
        self.assertEqual((status.block_time, status.learning_time), (0, 0))
        self.assertEqual(status.escalation_level, 0)

    def test_start_begins_a_learning_block(self):
        unit = started(at=1000)

        status = unit.status(1030)

        self.assertEqual(status.phase, Phase.LEARNING_BLOCK)
        self.assertEqual(status.started_at, 1000)
        self.assertEqual((status.block_time, status.learning_time), (30, 30))

    def test_distraction_is_reported_and_deducted(self):
        unit = started()
        unit.observe(phone(5))

        status = unit.status(25)

        self.assertEqual(status.distraction, Reason.PHONE)
        self.assertEqual(status.interruption_time, 20)
        self.assertEqual(status.escalation_level, 2)
        self.assertEqual((status.block_time, status.learning_time), (25, 5))

    def test_end_keeps_the_final_times(self):
        unit = started()
        unit.observe(phone(5))

        final = unit.command(Command.END, 25)

        self.assertEqual(final.phase, Phase.ENDED)
        self.assertEqual((final.block_time, final.learning_time), (25, 5))
        self.assertEqual(final.escalation_level, 0)
        self.assertIsNone(final.distraction)
        self.assertEqual(unit.observe(phone(60)), final)
        self.assertEqual(unit.status(500), final)

    def test_repeated_commands_change_nothing(self):
        # Button und Dashboard können beide denselben Befehl geben.
        unit = started()
        unit.command(Command.START, 30)
        self.assertEqual(unit.status(40).block_time, 40)

        final = unit.command(Command.END, 50)
        self.assertEqual(unit.command(Command.END, 60), final)

    def test_a_new_start_begins_a_new_unit(self):
        unit = started()
        unit.observe(phone(0))
        unit.command(Command.END, 50)

        unit.command(Command.START, 200)
        status = unit.status(210)

        self.assertEqual(status.phase, Phase.LEARNING_BLOCK)
        self.assertEqual(status.started_at, 200)
        self.assertEqual((status.block_time, status.learning_time), (10, 10))
        self.assertEqual(status.interruption_time, 0)

    def test_time_must_not_go_backwards(self):
        unit = started()
        unit.observe(normal(50))

        for call in (
            lambda: unit.observe(normal(49)),
            lambda: unit.status(49),
            lambda: unit.command(Command.END, 49),
        ):
            with self.assertRaises(ValueError):
                call()


class PauseTest(unittest.TestCase):
    def test_pause_follows_the_block_and_the_next_block_follows_the_pause(self):
        unit = started()

        for now, phase, block_time in (
            (99.9, Phase.LEARNING_BLOCK, 99.9),
            (100, Phase.PAUSE, 100),
            (119.9, Phase.PAUSE, 100),
            (120, Phase.LEARNING_BLOCK, 100),
            (150, Phase.LEARNING_BLOCK, 130),
            (230, Phase.PAUSE, 200),
        ):
            with self.subTest(now=now):
                status = unit.status(now)
                self.assertEqual(status.phase, phase)
                self.assertAlmostEqual(status.block_time, block_time)

    def test_default_times_are_25_and_5_minutes(self):
        unit = started(settings=Settings())

        self.assertEqual(unit.status(25 * 60 - 1).phase, Phase.LEARNING_BLOCK)
        self.assertEqual(unit.status(25 * 60).phase, Phase.PAUSE)
        self.assertEqual(unit.status(30 * 60).phase, Phase.LEARNING_BLOCK)

    def test_nothing_counts_in_a_pause(self):
        unit = started()
        unit.observe(normal(0))

        unit.observe(Observation(100, present=False, phone_visible=True))
        status = unit.observe(Observation(119, present=False, phone_visible=True))

        self.assertEqual(status.escalation_level, 0)
        self.assertIsNone(status.distraction)
        self.assertEqual(status.interruption_time, 0)
        self.assertEqual((status.block_time, status.learning_time), (100, 100))

    def test_a_running_distraction_ends_with_the_block(self):
        unit = started()
        unit.observe(phone(50))
        self.assertEqual(unit.status(99).escalation_level, 3)

        status = unit.status(100)

        self.assertEqual(status.escalation_level, 0)
        self.assertEqual(status.learning_time, 50)
        self.assertEqual(unit.status(110).learning_time, 50)

    def test_the_next_block_starts_its_ladder_at_zero(self):
        unit = started()
        unit.observe(phone(50))
        unit.observe(phone(110))

        status = unit.observe(phone(125))

        self.assertEqual(status.interruption_time, 0)
        self.assertEqual(status.escalation_level, 0)
        self.assertEqual(unit.status(135).escalation_level, 1)

    def test_learning_time_adds_up_over_all_blocks(self):
        unit = started()
        unit.observe(phone(10))
        unit.observe(normal(40))  # 30 s abgezogen
        unit.observe(phone(130))
        unit.observe(normal(145))  # 15 s abgezogen

        final = unit.command(Command.END, 160)

        self.assertEqual((final.block_time, final.learning_time), (140, 95))

    def test_blocks_without_observations_count_as_learning_time(self):
        unit = started()
        unit.observe(phone(80))

        status = unit.observe(normal(370))  # erst im vierten Lernblock wieder

        self.assertEqual((status.block_time, status.learning_time), (310, 290))

    def test_ending_in_a_pause_keeps_the_block_time(self):
        unit = started()

        final = unit.command(Command.END, 110)

        self.assertEqual((final.block_time, final.learning_time), (100, 100))


    def test_a_time_right_at_a_boundary_survives_rounding(self):
        # Hier liegt der berechnete Beginn des Blocks um ein Bit nach now.
        start = 692.5115100249162
        unit = started(at=start, settings=Settings(block_duration=120, pause_duration=30))

        status = unit.observe(phone(2042.511510024916))

        self.assertAlmostEqual(status.block_time, 9 * 120)


class TimelineTest(unittest.TestCase):
    def test_lists_each_distraction_with_beginning_end_and_reason(self):
        unit = started(at=1000)
        unit.observe(phone(1005))
        unit.observe(normal(1020))
        unit.observe(Observation(1040, present=False))
        unit.observe(normal(1070))

        self.assertEqual(
            unit.timeline(1080),
            [Distraction(1005, 1020, Reason.PHONE), Distraction(1040, 1070, Reason.ABSENT)],
        )

    def test_interruptions_below_the_tolerance_are_not_listed(self):
        unit = started()
        unit.observe(phone(5))
        unit.observe(normal(14))

        self.assertEqual(unit.timeline(50), [])

    def test_a_running_distraction_has_no_end_yet(self):
        unit = started()
        unit.observe(phone(5))

        self.assertEqual(unit.timeline(14), [])
        self.assertEqual(unit.timeline(15), [Distraction(5, None, Reason.PHONE)])

    def test_a_distraction_ends_where_a_long_gap_began(self):
        unit = started()
        unit.observe(phone(5))
        unit.observe(Observation(20))

        self.assertEqual(unit.timeline(21), [Distraction(5, None, Reason.PHONE)])
        self.assertEqual(unit.timeline(30), [Distraction(5, 20, Reason.PHONE)])

    def test_names_the_reason_that_lasted_longest(self):
        # Erst kurz den Kopf wegdrehen, dann weggehen: eine Ablenkung, Anlass Abwesenheit.
        unit = started()
        unit.observe(phone(5))
        unit.observe(Observation(7, present=False, phone_visible=False))
        unit.observe(normal(40))

        self.assertEqual(unit.timeline(50), [Distraction(5, 40, Reason.ABSENT)])

    def test_ends_with_the_block_and_collects_all_blocks(self):
        unit = started()
        unit.observe(phone(80))
        self.assertEqual(unit.timeline(110), [Distraction(80, 100, Reason.PHONE)])

        unit.observe(phone(110))  # Pause
        unit.observe(phone(130))

        self.assertEqual(
            unit.timeline(145),
            [Distraction(80, 100, Reason.PHONE), Distraction(130, None, Reason.PHONE)],
        )

    def test_a_gap_at_the_end_of_the_block_does_not_belong_to_the_distraction(self):
        unit = started()
        unit.observe(phone(80))
        unit.observe(Observation(99))

        self.assertEqual(unit.timeline(110), [Distraction(80, 99, Reason.PHONE)])

    def test_stays_after_the_end_and_is_empty_after_a_new_start(self):
        unit = started()
        unit.observe(phone(5))
        unit.command(Command.END, 25)

        self.assertEqual(unit.timeline(500), [Distraction(5, 25, Reason.PHONE)])

        unit.command(Command.START, 600)
        self.assertEqual(unit.timeline(600), [])


class WorkingDirectionTest(unittest.TestCase):
    def look(self, unit, start, end, yaw):
        """Vier Beobachtungen je Sekunde; liefert den letzten Stand."""
        for quarter in range(round(start * 4), round(end * 4)):
            status = unit.observe(
                Observation(quarter / 4, present=True, head_yaw_degrees=yaw)
            )
        return status

    def test_is_measured_in_the_first_three_seconds_after_the_start(self):
        unit = LearningUnit(SHORT)
        self.look(unit, 0, 10, 70)  # vor dem Start
        unit.command(Command.START, 10)

        before = self.look(unit, 10, 13, 30)
        after = self.look(unit, 13, 14, 30)

        self.assertIsNone(before.working_direction_degrees)
        self.assertEqual(after.working_direction_degrees, 30)

    def test_is_kept_for_the_following_blocks(self):
        unit = started()
        self.look(unit, 0, 5, 30)
        self.look(unit, 100, 120, -60)

        self.look(unit, 120, 131, -20)  # 50 Grad neben der Arbeitsrichtung
        status = unit.status(131)

        self.assertEqual(status.working_direction_degrees, 30)
        self.assertEqual(status.distraction, Reason.HEAD_TURNED)

    def test_is_measured_in_a_later_block_if_the_first_one_gave_none(self):
        unit = started()
        self.look(unit, 0, 5, None)

        status = self.look(unit, 120, 124, 15)

        self.assertEqual(status.working_direction_degrees, 15)

    def test_is_measured_again_for_a_new_unit(self):
        unit = started()
        self.look(unit, 0, 5, 30)
        unit.command(Command.END, 5)
        unit.command(Command.START, 10)

        status = self.look(unit, 10, 14, -10)

        self.assertEqual(status.working_direction_degrees, -10)


if __name__ == "__main__":
    unittest.main()
