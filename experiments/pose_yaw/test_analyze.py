import unittest

from analyze import analyze


def frame(condition, right_ear, left_ear):
    """Ein Bild; Ohren als (x, z) in World-Koordinaten (z kleiner = näher an der Kamera)."""
    return {
        "condition": condition,
        "world_right_x": str(right_ear[0]),
        "world_right_z": str(right_ear[1]),
        "world_left_x": str(left_ear[0]),
        "world_left_z": str(left_ear[1]),
    }


# Ohrabstand 2, Blick in die Kamera: das linke Ohr der Person liegt rechts im Bild.
FRONTAL = ((-1, 0), (1, 0))
# 30 Grad zur eigenen linken Seite: linkes Ohr weiter weg, rechtes näher.
LEFT_30 = ((-0.8660254, -0.5), (0.8660254, 0.5))
RIGHT_45 = ((-0.7071068, 0.7071068), (0.7071068, -0.7071068))


class AnalyzeTest(unittest.TestCase):
    def test_turning_left_is_positive_and_right_is_negative(self):
        result = analyze(
            [frame("neutral", *FRONTAL), frame("left", *LEFT_30), frame("right", *RIGHT_45)]
        )

        self.assertAlmostEqual(result["left"]["mean"], 30, places=4)
        self.assertAlmostEqual(result["right"]["mean"], -45, places=4)

    def test_noise_of_a_still_head_is_reported_as_spread(self):
        # +/- 1 Grad um die Mitte: Stichproben-Standardabweichung 1.
        result = analyze(
            [frame("neutral", (0, 0), (1, z)) for z in (-0.0174551, 0, 0.0174551)]
        )

        self.assertEqual(result["neutral"]["frames"], 3)
        self.assertAlmostEqual(result["neutral"]["stdev"], 1, places=4)
        self.assertAlmostEqual(result["neutral"]["min"], -1, places=4)
        self.assertAlmostEqual(result["neutral"]["max"], 1, places=4)

    def test_images_without_a_pose_are_counted_as_missed(self):
        lost = frame("left", ("", ""), ("", ""))
        result = analyze([frame("neutral", *FRONTAL), lost, frame("left", *LEFT_30), lost])

        self.assertEqual(result["left"]["frames"], 1)
        self.assertEqual(result["left"]["missed"], 2)
        self.assertAlmostEqual(result["left"]["mean"], 30, places=4)

    def test_a_section_without_any_pose_has_no_angle(self):
        result = analyze([frame("neutral", *FRONTAL), frame("down", ("", ""), ("", ""))])

        self.assertEqual(result["down"]["missed"], 1)
        self.assertIsNone(result["down"]["mean"])

    def test_visibility_of_the_worse_ear_is_reported(self):
        seen = frame("neutral", *FRONTAL) | {"world_right_visibility": "0.2", "world_left_visibility": "0.9"}
        better = frame("neutral", *FRONTAL) | {"world_right_visibility": "0.8", "world_left_visibility": "0.4"}

        result = analyze([seen, better])

        self.assertAlmostEqual(result["neutral"]["visibility"], 0.3)


if __name__ == "__main__":
    unittest.main()
