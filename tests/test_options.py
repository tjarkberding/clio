import argparse
import contextlib
import io
import unittest

from clio import Command, LearningUnit, Observation, Phase, Settings
from clio.options import add_arguments, settings_from


def parse(*argv):
    parser = argparse.ArgumentParser()
    add_arguments(parser)
    return parser.parse_args(argv)


class SettingsOptionTest(unittest.TestCase):
    def test_without_options_the_default_settings_apply(self):
        self.assertEqual(settings_from(parse()), Settings())

    def test_every_time_and_threshold_of_the_learning_logic_can_be_set(self):
        args = parse(
            "--block", "600", "--pause", "60", "--tolerance", "3",
            "--escalation", "4", "8", "12", "--unknown-gap", "1",
            "--head-turn-threshold", "30", "--working-direction", "-20",
            "--direction-duration", "2",
        )

        self.assertEqual(
            settings_from(args),
            Settings(
                block_duration=600,
                pause_duration=60,
                tolerance=3,
                escalation=(4, 8, 12),
                unknown_gap=1,
                head_turn_threshold_degrees=30,
                working_direction_degrees=-20,
                working_direction_duration=2,
            ),
        )

    def test_demo_mode_shows_ladder_and_pause_within_a_few_minutes(self):
        unit = LearningUnit(settings_from(parse("--demo")))
        unit.command(Command.START, 0)
        unit.observe(Observation(0, phone_visible=True))

        self.assertEqual(unit.status(20).escalation_level, 3)
        self.assertEqual(unit.status(120).phase, Phase.PAUSE)
        self.assertEqual(unit.status(150).phase, Phase.LEARNING_BLOCK)

    def test_single_values_override_the_demo_mode(self):
        settings = settings_from(parse("--demo", "--block", "60"))

        self.assertEqual(settings.block_duration, 60)
        self.assertEqual(settings.pause_duration, 30)

    def test_contradictory_times_are_rejected(self):
        with self.assertRaises(ValueError):
            settings_from(parse("--tolerance", "15"))

    def test_eye_thresholds_can_be_set(self):
        args = parse("--closed-score", "0.6", "--max-lowered", "10")

        self.assertEqual((args.closed_score, args.max_lowered), (0.6, 10))

    def test_unusable_eye_thresholds_are_rejected(self):
        for argv in (("--closed-score", "1.5"), ("--max-lowered", "nan")):
            with self.subTest(argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    parse(*argv)


if __name__ == "__main__":
    unittest.main()
