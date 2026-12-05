import math
import unittest

from clio.head_yaw import YawSmoother, matrix_lowered_degrees, matrix_yaw_degrees


def pose_matrix(yaw, pitch=0.0):
    """Transformationsmatrix eines um yaw nach links gedrehten, um pitch gesenkten Kopfes."""
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    # Erst nicken (um x), dann drehen (um y).
    return [
        [cy, sy * sp, sy * cp, 0.0],
        [0.0, cp, -sp, 0.0],
        [-sy, cy * sp, cy * cp, -50.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


class MatrixYawTest(unittest.TestCase):
    def test_facing_the_camera_is_zero(self):
        self.assertAlmostEqual(matrix_yaw_degrees(pose_matrix(0)), 0)

    def test_own_left_is_positive(self):
        self.assertAlmostEqual(matrix_yaw_degrees(pose_matrix(30)), 30)
        self.assertAlmostEqual(matrix_yaw_degrees(pose_matrix(-30)), -30)

    def test_lowered_head_does_not_change_the_angle(self):
        self.assertAlmostEqual(matrix_yaw_degrees(pose_matrix(10, pitch=40)), 10)

    def test_not_finite_is_unknown(self):
        broken = pose_matrix(0)
        broken[0][2] = math.nan
        self.assertIsNone(matrix_yaw_degrees(broken))


class MatrixLoweredTest(unittest.TestCase):
    def test_facing_the_camera_is_zero(self):
        self.assertAlmostEqual(matrix_lowered_degrees(pose_matrix(0)), 0)

    def test_lowered_is_positive(self):
        self.assertAlmostEqual(matrix_lowered_degrees(pose_matrix(0, pitch=40)), 40)
        self.assertAlmostEqual(matrix_lowered_degrees(pose_matrix(0, pitch=-20)), -20)

    def test_turned_head_does_not_change_the_angle(self):
        self.assertAlmostEqual(matrix_lowered_degrees(pose_matrix(50, pitch=30)), 30)

    def test_not_finite_is_unknown(self):
        broken = pose_matrix(0)
        broken[1][2] = math.nan
        self.assertIsNone(matrix_lowered_degrees(broken))


class YawSmootherTest(unittest.TestCase):
    def feed(self, values, step=0.07):
        smoother = YawSmoother()
        return [smoother.add(i * step, value) for i, value in enumerate(values)]

    def test_needs_a_few_values_first(self):
        self.assertEqual(self.feed([5, 5, 5]), [None, None, 5])

    def test_single_outlier_disappears(self):
        result = self.feed([2, 2, 2, 2, 70, 2, 2])
        self.assertEqual(result[2:], [2] * 5)

    def test_lasting_turn_comes_through(self):
        result = self.feed([0] * 8 + [30] * 8)
        self.assertEqual(result[-1], 30)

    def test_unknown_frame_is_unknown(self):
        self.assertIsNone(self.feed([5, 5, 5, 5, None])[-1])

    def test_old_values_are_forgotten(self):
        smoother = YawSmoother()
        for i in range(5):
            smoother.add(i * 0.07, 40)
        self.assertIsNone(smoother.add(10.0, 0))

    def test_jump_at_180_degrees(self):
        result = self.feed([179, -179, 179, -179, 179])
        self.assertGreater(abs(result[-1]), 178)


if __name__ == "__main__":
    unittest.main()
