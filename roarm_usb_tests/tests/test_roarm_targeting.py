import math
import unittest

from roarm_usb_tests.roarm_targeting import (
    Target,
    objective,
    solve_target,
)


class TargetingTests(unittest.TestCase):
    def test_minus_90_shoulder_points_horizontally(self) -> None:
        from roarm_usb_tests.roarm_targeting import forward_planar

        radial_mm, vertical_mm = forward_planar(
            shoulder_deg=-90.0,
            elbow_deg=0.0,
            upper_arm_mm=200.0,
            forearm_mm=100.0,
        )

        self.assertAlmostEqual(radial_mm, 300.0)
        self.assertAlmostEqual(vertical_mm, 0.0)

    def test_objective_is_zero_for_reachable_exact_pose(self) -> None:
        target = Target(width_mm=0.0, length_mm=300.0, height_mm=120.0)
        score = objective(
            base_deg=0.0,
            shoulder_deg=-90.0,
            elbow_deg=0.0,
            target=target,
            upper_arm_mm=200.0,
            forearm_mm=100.0,
            shoulder_height_mm=120.0,
        )
        self.assertEqual(score, 0.0)

    def test_solve_target_returns_best_pose_and_base_angle(self) -> None:
        pose = solve_target(
            Target(width_mm=100.0, length_mm=300.0, height_mm=250.0),
            upper_arm_mm=200.0,
            forearm_mm=100.0,
            shoulder_height_mm=120.0,
            grid_step_deg=5.0,
        )

        self.assertAlmostEqual(pose.base_deg, math.degrees(math.atan2(100.0, 300.0)))
        self.assertLess(pose.objective, 1.0)

    def test_objective_rejects_no_special_state(self) -> None:
        target = Target(width_mm=100.0, length_mm=-300.0, height_mm=250.0)
        score = objective(
            base_deg=180.0,
            shoulder_deg=0.0,
            elbow_deg=0.0,
            target=target,
            upper_arm_mm=200.0,
            forearm_mm=100.0,
            shoulder_height_mm=120.0,
        )
        self.assertTrue(math.isfinite(score))


if __name__ == "__main__":
    unittest.main()
