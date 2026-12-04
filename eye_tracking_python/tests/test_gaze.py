import unittest

from eye_tracking_python.gaze import (
    GazeCalibration,
    TARGETS,
    is_on_display,
    screen_relative_direction,
)


class CalibrationTests(unittest.TestCase):
    def test_maps_median_of_multiple_frames_and_detects_display_bounds(self) -> None:
        groups = [
            [
                (target[0] - 0.01, target[1] + 0.01),
                target,
                (target[0] + 0.01, target[1] - 0.01),
            ]
            for target in TARGETS
        ]
        calibration = GazeCalibration.fit(groups)

        for target in TARGETS:
            estimated = calibration.estimate(target)
            self.assertAlmostEqual(estimated[0], target[0], places=7)
            self.assertAlmostEqual(estimated[1], target[1], places=7)

        self.assertTrue(is_on_display(calibration.estimate((0.5, 0.5))))
        self.assertFalse(is_on_display(calibration.estimate((1.2, 0.5))))

    def test_requires_multiple_frames_for_each_target(self) -> None:
        with self.assertRaisesRegex(ValueError, "mindestens zwei"):
            GazeCalibration.fit([[(0.0, 0.0)]] * len(TARGETS))

    def test_screen_direction_follows_calibrated_point(self) -> None:
        direction = screen_relative_direction((0.9, 0.1), 0.02)
        self.assertIsNotNone(direction)
        self.assertAlmostEqual(direction[0], 2**-0.5)
        self.assertAlmostEqual(direction[1], -(2**-0.5))
        self.assertIsNone(screen_relative_direction((0.505, 0.5), 0.02))


if __name__ == "__main__":
    unittest.main()
