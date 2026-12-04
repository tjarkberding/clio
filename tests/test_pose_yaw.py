import math
import unittest

from experiments.pose_yaw import analyze_rows


def row(condition, angle_degrees, timestamp_ms=""):
    angle = math.radians(angle_degrees)
    return {
        "condition": condition,
        "timestamp_ms": timestamp_ms,
        "left_x": "0",
        "left_z": "0",
        "right_x": str(math.cos(angle)),
        "right_z": str(math.sin(angle)),
    }


class PoseYawTests(unittest.TestCase):
    def test_left_and_right_turns_have_opposite_signed_angles(self):
        result = analyze_rows(
            [row("neutral", 0), row("left", 25), row("right", -30)]
        )

        self.assertAlmostEqual(result["frames"][1]["yaw_degrees"], 25)
        self.assertAlmostEqual(result["frames"][2]["yaw_degrees"], -30)

    def test_pitch_only_coordinate_change_does_not_change_xz_yaw(self):
        neutral = row("neutral", 0)
        lowered = row("down", 0)
        lowered["left_y"] = "0.5"
        lowered["right_y"] = "0.5"
        result = analyze_rows([neutral, lowered])

        self.assertAlmostEqual(result["frames"][1]["yaw_degrees"], 0)

    def test_stationary_noise_is_reported_as_sample_standard_deviation(self):
        result = analyze_rows(
            [row("neutral", -1), row("neutral", 0), row("neutral", 1)]
        )

        self.assertEqual(result["summary"]["neutral"]["samples"], 3)
        self.assertAlmostEqual(
            result["summary"]["neutral"]["stdev_degrees"], 1
        )


if __name__ == "__main__":
    unittest.main()
