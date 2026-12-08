import unittest

from replenish.forecast import moving_average


class MovingAverageTest(unittest.TestCase):
    def test_uses_last_window(self):
        self.assertEqual(moving_average([1, 2, 3, 4, 5], window=2), 4.5)

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            moving_average([])


if __name__ == "__main__":
    unittest.main()
