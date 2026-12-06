import unittest
from types import SimpleNamespace

import cv2
import numpy as np

from face_safety.app import (
    LEFT_CHEEK,
    LEFT_EYE,
    RIGHT_CHEEK,
    RIGHT_EYE,
    _camera_facing_side,
    camera_key_action,
    draw_face_safety_overlay,
    landmark_to_pixel,
    should_emit_green_center,
)


class LandmarkCoordinateTests(unittest.TestCase):
    def test_maps_normalized_coordinates_to_frame_pixels(self) -> None:
        landmark = SimpleNamespace(x=0.5, y=0.25)

        self.assertEqual(landmark_to_pixel(landmark, 640, 480), (320, 120))

    def test_clamps_coordinates_outside_frame(self) -> None:
        self.assertEqual(landmark_to_pixel(SimpleNamespace(x=-0.1, y=1.2), 100, 50), (0, 49))

    def test_camera_key_codes_map_to_tracker_controls(self) -> None:
        self.assertEqual(camera_key_action(2424832), "left")
        self.assertEqual(camera_key_action(65364), "down")
        self.assertEqual(camera_key_action(ord("t")), "elbow_step")
        self.assertEqual(camera_key_action(ord("r")), "elbow_reset")
        self.assertIsNone(camera_key_action(ord("e")))
        self.assertEqual(camera_key_action(ord("Q")), "quit")
        self.assertIsNone(camera_key_action(ord("x")))

    def test_green_centers_are_emitted_at_most_twice_per_second(self) -> None:
        self.assertTrue(should_emit_green_center(0.0, None))
        self.assertFalse(should_emit_green_center(0.49, 0.0))
        self.assertTrue(should_emit_green_center(0.5, 0.0))


class FaceSafetyOverlayTests(unittest.TestCase):
    def test_returns_active_green_cheek_center_in_frame_pixels(self) -> None:
        landmarks = [SimpleNamespace(x=0.5, y=0.5, z=0.0) for _ in range(478)]
        cheek_points = {
            234: (0.2, 0.3),
            93: (0.21, 0.38),
            132: (0.22, 0.46),
            58: (0.23, 0.54),
            172: (0.24, 0.62),
            136: (0.25, 0.70),
            454: (0.8, 0.3),
            323: (0.79, 0.38),
            361: (0.78, 0.46),
            288: (0.77, 0.54),
            397: (0.76, 0.62),
            365: (0.75, 0.70),
        }
        for index, (x, y) in cheek_points.items():
            depth = -0.05 if index in LEFT_CHEEK else 0.05
            landmarks[index] = SimpleNamespace(x=x, y=y, z=depth)

        frame = np.zeros((200, 200, 3), dtype=np.uint8)
        green_center = draw_face_safety_overlay(frame, landmarks)

        self.assertIsNotNone(green_center)
        assert green_center is not None
        x, y = green_center
        self.assertTrue(0 <= x < frame.shape[1])
        self.assertTrue(0 <= y < frame.shape[0])
        self.assertLess(x, frame.shape[1] // 2)
        self.assertGreater(int(frame[y, x, 1]), int(frame[y, x, 2]))

    def test_only_eyes_are_red_and_cheeks_are_green(self) -> None:
        landmarks = [SimpleNamespace(x=0.5, y=0.5) for _ in range(478)]
        cheek_points = {
            234: (0.2, 0.3),
            93: (0.21, 0.38),
            132: (0.22, 0.46),
            58: (0.23, 0.54),
            172: (0.24, 0.62),
            136: (0.25, 0.70),
            454: (0.8, 0.3),
            323: (0.79, 0.38),
            361: (0.78, 0.46),
            288: (0.77, 0.54),
            397: (0.76, 0.62),
            365: (0.75, 0.70),
        }
        for index, point in cheek_points.items():
            depth = -0.05 if index in LEFT_CHEEK else 0.05
            landmarks[index] = SimpleNamespace(x=point[0], y=point[1], z=depth)

        for indices, center_x in ((LEFT_EYE, 0.37), (RIGHT_EYE, 0.63)):
            angles = np.linspace(0, 2 * np.pi, len(indices), endpoint=False)
            for index, angle in zip(indices, angles):
                landmarks[index] = SimpleNamespace(
                    x=center_x + 0.07 * np.cos(angle),
                    y=0.38 + 0.035 * np.sin(angle),
                    z=0.0,
                )

        frame = np.zeros((200, 200, 3), dtype=np.uint8)
        draw_face_safety_overlay(frame, landmarks)

        cheek_pixel = frame[103, 48]
        eye_pixel = frame[76, 74]
        lower_cheek_pixel = frame[139, 50]
        inner_row_pixel = frame[107, 74]
        turned_away_pixel = frame[107, 139]
        face_pixel = frame[130, 100]
        self.assertGreater(int(cheek_pixel[1]), int(cheek_pixel[2]))
        self.assertGreater(int(eye_pixel[2]), int(eye_pixel[1]))
        self.assertGreater(int(lower_cheek_pixel[1]), int(lower_cheek_pixel[2]))
        self.assertGreater(int(inner_row_pixel[1]), int(inner_row_pixel[2]))
        self.assertEqual(int(turned_away_pixel[0]), int(turned_away_pixel[1]))
        self.assertEqual(int(turned_away_pixel[1]), int(turned_away_pixel[2]))
        self.assertGreater(int(turned_away_pixel[0]), 0)
        self.assertTrue(np.array_equal(face_pixel, (0, 0, 0)))
        self.assertEqual(len(LEFT_CHEEK), 6)
        self.assertEqual(len(RIGHT_CHEEK), 6)

    def test_depth_classification_selects_exactly_one_side(self) -> None:
        landmarks = [SimpleNamespace(x=0.5, y=0.5, z=0.0) for _ in range(478)]
        landmarks[234] = SimpleNamespace(x=0.2, y=0.5, z=0.0)
        landmarks[454] = SimpleNamespace(x=0.8, y=0.5, z=0.0)

        for index in LEFT_CHEEK:
            landmarks[index] = SimpleNamespace(x=0.3, y=0.5, z=-0.04)
        for index in RIGHT_CHEEK:
            landmarks[index] = SimpleNamespace(x=0.7, y=0.5, z=0.04)
        self.assertEqual(_camera_facing_side(landmarks), "left")

        for index in LEFT_CHEEK:
            landmarks[index] = SimpleNamespace(x=0.3, y=0.5, z=0.04)
        for index in RIGHT_CHEEK:
            landmarks[index] = SimpleNamespace(x=0.7, y=0.5, z=-0.04)
        self.assertEqual(_camera_facing_side(landmarks), "right")

        for index in LEFT_CHEEK:
            landmarks[index] = SimpleNamespace(x=0.3, y=0.5, z=0.0)
        for index in RIGHT_CHEEK:
            landmarks[index] = SimpleNamespace(x=0.7, y=0.5, z=0.0)
        self.assertEqual(_camera_facing_side(landmarks), "left")


if __name__ == "__main__":
    unittest.main()
