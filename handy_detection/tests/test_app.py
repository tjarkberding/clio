import unittest
from types import SimpleNamespace

from handy_detection.app import filter_phone_detections, is_phone_label


class PhoneDetectionTests(unittest.TestCase):
    def test_recognizes_phone_label_variants_case_insensitively(self) -> None:
        for label in ("cell phone", "Mobile Phone", "smartphone", "  phone  "):
            with self.subTest(label=label):
                self.assertTrue(is_phone_label(label))

    def test_does_not_match_unrelated_or_partial_labels(self) -> None:
        for label in (None, "person", "telephone pole", "phone case"):
            with self.subTest(label=label):
                self.assertFalse(is_phone_label(label))

    def test_filters_using_category_name_or_display_name(self) -> None:
        phone = SimpleNamespace(
            categories=[
                SimpleNamespace(category_name="cell phone", display_name="Handy")
            ]
        )
        phone_by_display_name = SimpleNamespace(
            categories=[
                SimpleNamespace(category_name="", display_name="smartphone")
            ]
        )
        person = SimpleNamespace(
            categories=[
                SimpleNamespace(category_name="person", display_name="person")
            ]
        )

        self.assertEqual(
            filter_phone_detections([phone, person, phone_by_display_name]),
            [phone, phone_by_display_name],
        )


if __name__ == "__main__":
    unittest.main()
