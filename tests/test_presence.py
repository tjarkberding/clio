import unittest
from collections import namedtuple

from clio.presence import a_wrist_visible, is_present, wrists_visible

Point = namedtuple("Point", "visibility")


def pose(**visible):
    """33 unsichtbare Punkte, außer den genannten."""
    points = [Point(0.0)] * 33
    for name, index in {"nose": 0, "left": 11, "right": 12, "wrist_left": 15, "wrist_right": 16, "knee": 25}.items():
        points[index] = Point(visible.get(name, 0.0))
    return points


class PresenceTest(unittest.TestCase):
    def test_no_pose_is_absent(self):
        self.assertIs(is_present([]), False)

    def test_upper_body_is_present(self):
        self.assertIs(is_present([pose(nose=1.0, left=1.0, right=1.0)]), True)

    def test_one_visible_point_is_enough(self):
        self.assertIs(is_present([pose(right=0.9)]), True)
        self.assertIs(is_present([pose(nose=0.9)]), True)

    def test_pose_without_visible_upper_body_is_absent(self):
        self.assertIs(is_present([pose(nose=0.1, left=0.2, knee=1.0)]), False)

    def test_gestures_need_both_wrists_in_view(self):
        self.assertTrue(wrists_visible([pose(wrist_left=0.9, wrist_right=0.9)]))
        self.assertFalse(wrists_visible([pose(wrist_left=0.9)]))
        self.assertFalse(wrists_visible([]))
        self.assertTrue(a_wrist_visible([pose(wrist_left=0.9)]))
        self.assertFalse(a_wrist_visible([pose()]))


if __name__ == "__main__":
    unittest.main()
