import unittest
from collections import namedtuple

from clio.eyes import closure_score

Category = namedtuple("Category", "category_name score")


class ClosureScoreTest(unittest.TestCase):
    def test_a_wink_counts_as_open(self):
        shapes = [Category("eyeBlinkLeft", 0.9), Category("eyeBlinkRight", 0.1)]

        self.assertEqual(closure_score(shapes), 0.1)

    def test_other_blendshapes_are_ignored(self):
        shapes = [
            Category("jawOpen", 0.0),
            Category("eyeBlinkLeft", 0.7),
            Category("eyeBlinkRight", 0.8),
        ]

        self.assertEqual(closure_score(shapes), 0.7)

    def test_missing_eye_is_unknown(self):
        self.assertIsNone(closure_score([Category("eyeBlinkLeft", 0.9)]))


if __name__ == "__main__":
    unittest.main()
