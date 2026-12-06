import json
import math
import unittest
from unittest.mock import patch

import curses

from roarm_usb_tests.roarm_keyboard import (
    RoArmController,
    circle_points,
    coordinate_command,
    joint_angle_command,
    joint_circle_points,
    key_step,
    next_target,
    validate_joint_state,
)


class FakeTrackingConnection:
    def __init__(self) -> None:
        self.writes: list[bytes] = []

    def write(self, data: bytes) -> int:
        self.writes.append(data)
        return len(data)

    def flush(self) -> None:
        pass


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

    def test_elbow_angle_command_accepts_full_turn_from_zero(self) -> None:
        self.assertEqual(joint_angle_command(3, 360.0)["angle"], 360.0)
        self.assertEqual(joint_angle_command(3, -360.0)["angle"], -360.0)

    def test_elbow_step_can_cross_the_old_180_degree_limit(self) -> None:
        connection = FakeTrackingConnection()
        controller = RoArmController(connection)
        controller.set_elbow_target_from_state({"e": math.radians(180.0)})
        state = {
            "b": 0.0,
            "s": 0.0,
            "torswitchB": 1,
            "torswitchS": 1,
        }
        with patch.object(controller, "read_state", return_value=state):
            self.assertAlmostEqual(controller.step_elbow(60.0, 20.0), 240.0)

        command = json.loads(connection.writes[0])
        self.assertEqual(command["angle"], 240.0)

    def test_elbow_steps_add_one_degree_to_cached_target(self) -> None:
        connection = FakeTrackingConnection()
        controller = RoArmController(connection)
        controller.set_elbow_target_from_state({"e": math.radians(30.0)})
        state = {
            "b": 0.0,
            "s": 0.0,
            "torswitchB": 1,
            "torswitchS": 1,
        }
        with patch.object(controller, "read_state", return_value=state):
            self.assertAlmostEqual(controller.step_elbow(1.0, 20.0), 31.0)
            self.assertAlmostEqual(controller.step_elbow(1.0, 20.0), 32.0)

        commands = [json.loads(command) for command in connection.writes]
        self.assertEqual(len(commands), 2)
        for command, angle in zip(commands, (31.0, 32.0)):
            self.assertEqual(
                {key: value for key, value in command.items() if key != "angle"},
                {"T": 121, "joint": 3, "spd": 20.0, "acc": 5.0},
            )
            self.assertAlmostEqual(command["angle"], angle)

    def test_elbow_step_can_complete_one_turn_from_its_starting_angle(self) -> None:
        connection = FakeTrackingConnection()
        controller = RoArmController(connection)
        start_deg = 30.4
        controller.set_elbow_target_from_state({"e": math.radians(start_deg)})
        state = {
            "b": 0.0,
            "s": 0.0,
            "torswitchB": 1,
            "torswitchS": 1,
        }
        with patch.object(
            controller,
            "read_state",
            return_value=state,
        ):
            for _ in range(6):
                controller.step_elbow(60.0, 20.0)
            self.assertAlmostEqual(controller.step_elbow(-360.0, 20.0), start_deg)
            self.assertAlmostEqual(controller.step_elbow(-360.0, 20.0), start_deg - 360.0)
            self.assertAlmostEqual(controller.step_elbow(360.0, 20.0), start_deg)
            with self.assertRaisesRegex(ValueError, "außerhalb"):
                controller.step_elbow(360.1, 20.0)

        commands = [json.loads(command) for command in connection.writes]
        self.assertAlmostEqual(commands[5]["angle"], start_deg + 360.0)
        self.assertAlmostEqual(commands[6]["angle"], start_deg)
        self.assertAlmostEqual(commands[7]["angle"], start_deg - 360.0)
        self.assertAlmostEqual(commands[8]["angle"], start_deg)
        self.assertEqual(len(commands), 9)

    def test_elbow_can_start_from_feedback_above_360_degrees(self) -> None:
        connection = FakeTrackingConnection()
        controller = RoArmController(connection)
        start_deg = 390.4
        controller.set_elbow_target_from_state({"e": math.radians(start_deg)})
        state = {
            "b": 0.0,
            "s": 0.0,
            "torswitchB": 1,
            "torswitchS": 1,
        }
        with patch.object(controller, "read_state", return_value=state):
            self.assertAlmostEqual(controller.step_elbow(60.0, 20.0), start_deg + 60.0)

    def test_joint_state_accepts_feedback_outside_command_limits(self) -> None:
        validate_joint_state({"b": math.radians(181), "s": math.radians(-181)})

    def test_tracking_targets_require_torque_and_use_requested_speed(self) -> None:
        connection = FakeTrackingConnection()
        controller = RoArmController(connection)
        state = {
            "b": 0.0,
            "s": 0.0,
            "torswitchB": 1,
            "torswitchS": 1,
        }
        with patch.object(controller, "read_state", return_value=state):
            controller.send_joint_targets({1: 15.0, 2: -5.0}, 20.0)

        self.assertEqual(len(connection.writes), 2)
        self.assertEqual(
            json.loads(connection.writes[0]),
            {"T": 121, "joint": 1, "angle": 15.0, "spd": 20.0, "acc": 5.0},
        )
        self.assertEqual(
            json.loads(connection.writes[1]),
            {"T": 121, "joint": 2, "angle": -5.0, "spd": 20.0, "acc": 5.0},
        )

    def test_tracking_does_not_send_without_confirmed_torque(self) -> None:
        connection = FakeTrackingConnection()
        controller = RoArmController(connection)
        state = {
            "b": 0.0,
            "s": 0.0,
            "torswitchB": 1,
            "torswitchS": 0,
        }
        with patch.object(controller, "read_state", return_value=state):
            with self.assertRaisesRegex(RuntimeError, "nicht bestätigt"):
                controller.send_joint_targets({1: 15.0, 2: -5.0}, 20.0)

        self.assertEqual(connection.writes, [])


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
