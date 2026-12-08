import unittest

from stockroom.shelf import total_units


class TotalUnitsTest(unittest.TestCase):
    def test_sums_counts(self):
        self.assertEqual(total_units([3, 4, 5]), 12)

    def test_rejects_negative(self):
        with self.assertRaises(ValueError):
            total_units([3, -1])


if __name__ == "__main__":
    unittest.main()
