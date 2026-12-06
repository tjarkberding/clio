import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from roarm_usb_tests.roarm_face_tracker import (
    GreenCenter,
    camera_python_path,
    clamp_to_start_window,
    elbow_command_speed_deg_s,
    image_center_to_joint_targets,
    parse_green_center,
    parse_tracker_key,
    rate_limited_target,
    track_centers,
    update_manual_offsets,
)


class CameraPythonPathTests(unittest.TestCase):
    def test_preserves_virtual_environment_interpreter_symlink(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            target = root / "python3"
            target.touch()
            interpreter = root / ".venv" / "bin" / "python"
            interpreter.parent.mkdir(parents=True)
            interpreter.symlink_to(target)

            self.assertEqual(camera_python_path(interpreter), interpreter)
            self.assertNotEqual(camera_python_path(interpreter), interpreter.resolve())


class GreenCenterProtocolTests(unittest.TestCase):
    def test_parses_coordinates_and_frame_dimensions(self) -> None:
        self.assertEqual(
            parse_green_center("GREEN_CENTER x=12 y=34 width=640 height=480"),
            GreenCenter(x=12, y=34, width=640, height=480),
        )

    def test_rejects_coordinates_outside_frame(self) -> None:
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            parse_green_center("GREEN_CENTER x=640 y=34 width=640 height=480")

    def test_rejects_missing_frame_dimensions(self) -> None:
        with self.assertRaisesRegex(ValueError, "genau die Felder"):
            parse_green_center("GREEN_CENTER x=12 y=34")

    def test_parses_keyboard_events(self) -> None:
        self.assertEqual(parse_tracker_key("TRACK_KEY key=left"), "left")
        self.assertEqual(parse_tracker_key("TRACK_KEY key=elbow_step"), "elbow_step")
        self.assertEqual(parse_tracker_key("TRACK_KEY key=elbow_reset"), "elbow_reset")
        self.assertEqual(parse_tracker_key("GREEN_CENTER x=12 y=34 width=640 height=480"), None)
        with self.assertRaisesRegex(ValueError, "Unbekannte"):
            parse_tracker_key("TRACK_KEY key=diagonal")


class ImageToJointTests(unittest.TestCase):
    def test_image_center_maps_to_calibrated_joint_centers(self) -> None:
        center = GreenCenter(x=50, y=50, width=101, height=101)
        self.assertEqual(
            image_center_to_joint_targets(center, 90.0, 15.0, -20.0),
            (15.0, -20.0),
        )

    def test_left_and_upper_image_positions_turn_base_left_and_shoulder_up(self) -> None:
        center = GreenCenter(x=0, y=0, width=101, height=101)
        base, shoulder = image_center_to_joint_targets(center, 90.0, 0.0, 0.0)
        self.assertAlmostEqual(base, 450.0)
        self.assertAlmostEqual(shoulder, -450.0)

    def test_clamps_targets_to_start_pose_and_joint_limits(self) -> None:
        self.assertEqual(clamp_to_start_window(200.0, 170.0, 1), 180.0)
        self.assertEqual(clamp_to_start_window(-100.0, 80.0, 2, 70.0), 10.0)

    def test_rate_limit_caps_steps_after_long_camera_gaps(self) -> None:
        self.assertEqual(rate_limited_target(0.0, 30.0, 20.0, 5.0), 10.0)

    def test_elbow_speed_is_multiplied_and_limited_to_controller_maximum(self) -> None:
        self.assertEqual(elbow_command_speed_deg_s(2.5), 50.0)
        self.assertEqual(elbow_command_speed_deg_s(20.0), 100.0)

    def test_manual_arrow_steps_are_added_to_persistent_offsets(self) -> None:
        base, shoulder, base_delta, shoulder_delta = update_manual_offsets(
            "left", 0.0, 0.0, 70.0
        )
        self.assertEqual(
            (base, shoulder, base_delta, shoulder_delta),
            (15.0, 0.0, 15.0, 0.0),
        )
        base, shoulder, base_delta, shoulder_delta = update_manual_offsets(
            "up", base, shoulder, 70.0
        )
        self.assertEqual(
            (base, shoulder, base_delta, shoulder_delta),
            (15.0, -15.0, 0.0, -15.0),
        )

    def test_manual_offsets_respect_tracking_deviation_limit(self) -> None:
        base, _, base_delta, _ = update_manual_offsets("left", 60.0, 0.0, 70.0)
        self.assertEqual((base, base_delta), (70.0, 10.0))

    def test_tracker_sends_rate_limited_targets_from_camera_center(self) -> None:
        class FakeController:
            def __init__(self) -> None:
                self.commands: list[tuple[dict[int, float], float]] = []
                self.elbow_steps: list[tuple[float, float]] = []

            def send_joint_targets(
                self, targets: dict[int, float], speed_deg_s: float
            ) -> None:
                self.commands.append((targets, speed_deg_s))

            def step_elbow(self, delta_deg: float, speed_deg_s: float) -> float:
                self.elbow_steps.append((delta_deg, speed_deg_s))
                return 1.0

        controller = FakeController()
        line = "GREEN_CENTER x=0 y=0 width=101 height=101"
        with patch(
            "roarm_usb_tests.roarm_face_tracker.time.monotonic",
            side_effect=(1.0, 1.1, 1.2),
        ):
            track_centers(
            [
                line,
                "GREEN_CENTER x=100 y=100 width=101 height=101",
            ],
                controller,
                start_base_deg=0.0,
                start_shoulder_deg=0.0,
            start_elbow_deg=25.0,
                horizontal_fov_deg=90.0,
                base_center_deg=0.0,
                shoulder_center_deg=0.0,
                speed_deg_s=20.0,
                max_deviation_deg=70.0,
            )

        self.assertEqual(controller.commands, [({1: 10.0, 2: -10.0}, 20.0)])

    def test_tracker_applies_offsets_and_elbow_step_and_reset(self) -> None:
        class FakeController:
            def __init__(self) -> None:
                self.commands: list[tuple[dict[int, float], float]] = []
                self.elbow_steps: list[tuple[float, float]] = []
                self.elbow_target_deg = 30.0

            def send_joint_targets(
                self, targets: dict[int, float], speed_deg_s: float
            ) -> None:
                self.commands.append((targets, speed_deg_s))

            def step_elbow(self, delta_deg: float, speed_deg_s: float) -> float:
                self.elbow_steps.append((delta_deg, speed_deg_s))
                self.elbow_target_deg += delta_deg
                return self.elbow_target_deg

        controller = FakeController()
        with patch("roarm_usb_tests.roarm_face_tracker.time.monotonic", return_value=1.0):
            track_centers(
                [
                    "TRACK_KEY key=left",
                    "GREEN_CENTER x=50 y=50 width=101 height=101",
                    "TRACK_KEY key=elbow_step",
                    "TRACK_KEY key=elbow_reset",
                ],
                controller,
                start_base_deg=0.0,
                start_shoulder_deg=0.0,
                start_elbow_deg=30.0,
                horizontal_fov_deg=90.0,
                base_center_deg=0.0,
                shoulder_center_deg=0.0,
                speed_deg_s=20.0,
                max_deviation_deg=70.0,
            )

        self.assertEqual(
            controller.commands,
            [({1: 15.0}, 20.0)],
        )
        self.assertEqual(
            controller.elbow_steps,
            [(60.0, 100.0), (-60.0, 100.0)],
        )


if __name__ == "__main__":
    unittest.main()
