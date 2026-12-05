import math
import unittest

import curses

from roarm_usb_tests.roarm_keyboard import (
    circle_points,
    coordinate_command,
    joint_angle_command,
    joint_circle_points,
    key_step,
    next_target,
    validate_joint_state,
)


class KeyboardMappingTests(unittest.TestCase):
    def test_arrow_keys_map_to_base_and_shoulder_directions(self) -> None:
        self.assertEqual(key_step(curses.KEY_LEFT), (1, 15.0))
        self.assertEqual(key_step(curses.KEY_RIGHT), (1, -15.0))
        self.assertEqual(key_step(curses.KEY_UP), (2, -15.0))
        self.assertEqual(key_step(curses.KEY_DOWN), (2, 15.0))

    def test_each_step_changes_exactly_fifteen_degrees(self) -> None:
        self.assertEqual(next_target(1, -10.0, 15.0), 5.0)
        self.assertEqual(next_target(2, 10.0, -15.0), -5.0)

    def test_step_rejects_targets_outside_joint_limits(self) -> None:
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            next_target(1, 180.0, 15.0)
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            next_target(2, -180.0, -15.0)

    def test_angle_command_uses_requested_speed_and_joint(self) -> None:
        self.assertEqual(
            joint_angle_command(1, 15.0),
            {"T": 121, "joint": 1, "angle": 15.0, "spd": 100.0, "acc": 5.0},
        )

    def test_angle_command_rejects_out_of_range_targets(self) -> None:
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            joint_angle_command(2, 95.0)

    def test_joint_state_accepts_feedback_outside_command_limits(self) -> None:
        validate_joint_state({"b": math.radians(181), "s": math.radians(-181)})


class CircleTests(unittest.TestCase):
    def test_circle_points_use_current_position_as_center(self) -> None:
        points = circle_points({"x": 200.0, "y": 10.0, "z": 300.0}, 40.0)

        self.assertEqual(len(points), 16)
        self.assertAlmostEqual(points[0]["x"], 240.0)
        self.assertAlmostEqual(points[0]["y"], 10.0)
        self.assertAlmostEqual(points[0]["z"], 300.0)
        self.assertAlmostEqual(
            math.sqrt(
                (points[4]["x"] - 200.0) ** 2
                + (points[4]["z"] - 300.0) ** 2
            ),
            40.0,
            places=7,
        )

    def test_coordinate_command_contains_target_position(self) -> None:
        self.assertEqual(
            coordinate_command({"x": 240.0, "y": 10.0, "z": 300.0}),
            {"T": 104, "x": 240.0, "y": 10.0, "z": 300.0},
        )

    def test_joint_circle_moves_base_and_shoulder_together(self) -> None:
        points = joint_circle_points({"b": math.radians(20.0), "s": math.radians(-10.0)}, 15.0)

        self.assertEqual(len(points), 16)
        self.assertAlmostEqual(points[0][0], 35.0, places=7)
        self.assertAlmostEqual(points[0][1], -10.0, places=7)
        self.assertAlmostEqual(points[4][0], 20.0, places=7)
        self.assertAlmostEqual(points[4][1], 5.0, places=7)

    def test_joint_circle_rejects_reach_outside_joint_limits(self) -> None:
        with self.assertRaisesRegex(ValueError, "Winkelbereich"):
            joint_circle_points({"b": math.radians(170.0), "s": math.radians(-80.0)}, 15.0)

if __name__ == "__main__":
    unittest.main()
