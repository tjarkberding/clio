import unittest
from types import SimpleNamespace

import numpy as np

from eye_tracking_python.l2cs_model import face_crop


class FaceCropTests(unittest.TestCase):
    def test_crop_uses_face_landmark_bounds(self) -> None:
        landmarks = [SimpleNamespace(x=0.5, y=0.5) for _ in range(468)]
        landmarks[0] = SimpleNamespace(x=0.25, y=0.2)
        landmarks[1] = SimpleNamespace(x=0.75, y=0.8)
        frame = np.zeros((100, 200, 3), dtype=np.uint8)

        crop = face_crop(frame, landmarks, padding=0)

        self.assertEqual(crop.shape, (60, 100, 3))


if __name__ == "__main__":
    unittest.main()
