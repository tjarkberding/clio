import unittest

from clio.thumbs_up import is_thumbs_up


def hand(thumb, fingers):
    """21 Punkte in Pixeln, Handlänge etwa 100. thumb: Punkte 1 bis 4, fingers: 5 bis 20."""
    return [(300, 400), *thumb, *fingers]


UP = [(330, 370), (355, 335), (360, 295), (362, 255)]
TUCKED = [(330, 370), (360, 350), (385, 348), (410, 345)]
# Zeige- bis kleiner Finger, je Grundgelenk, Mittelgelenk, Endgelenk, Spitze.
CURLED = [
    (400, 360), (440, 350), (425, 355), (390, 355),
    (400, 390), (445, 385), (430, 390), (395, 390),
    (398, 415), (440, 415), (425, 420), (390, 420),
    (390, 438), (425, 440), (410, 445), (385, 445),
]
OPEN = [
    (400, 360), (440, 350), (470, 345), (500, 340),
    (400, 390), (445, 388), (480, 386), (515, 385),
    (398, 415), (440, 418), (470, 420), (500, 422),
    (390, 438), (425, 445), (450, 450), (475, 455),
]


class IsThumbsUpTest(unittest.TestCase):
    def test_a_fist_with_the_thumb_up_either_side(self):
        right = hand(UP, CURLED)
        self.assertTrue(is_thumbs_up(right))
        self.assertTrue(is_thumbs_up([(640 - x, y) for x, y in right]))

    def test_anything_else(self):
        thumbs_down = [(x, 800 - y) for x, y in hand(UP, CURLED)]
        sideways = [(y, x) for x, y in hand(UP, CURLED)]
        for name, points in (
            ("Daumen nach unten", thumbs_down),
            ("Daumen zur Seite", sideways),
            ("Faust", hand(TUCKED, CURLED)),
            ("offene Hand mit Daumen oben", hand(UP, OPEN)),
            ("alles auf einem Punkt", [(0, 0)] * 21),
        ):
            with self.subTest(name):
                self.assertFalse(is_thumbs_up(points))


if __name__ == "__main__":
    unittest.main()
