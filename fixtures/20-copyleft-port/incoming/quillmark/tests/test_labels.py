import unittest

from inkwell.labels import parse_label, shelf_label


class LabelsTest(unittest.TestCase):
    def test_label(self):
        self.assertEqual(shelf_label("a", 7, 3), "A-07-3")

    def test_round_trip(self):
        self.assertEqual(parse_label(shelf_label("c", 12, 1)), ("C", 12, 1))

    def test_rejects_zero_bay(self):
        with self.assertRaises(ValueError):
            shelf_label("a", 0, 1)


if __name__ == "__main__":
    unittest.main()
