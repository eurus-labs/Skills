import unittest

from shop.cart import apply_percent, total


class TestCart(unittest.TestCase):
    def test_total(self):
        self.assertEqual(total([(2.5, 2), (1.0, 3)]), 8.0)

    def test_percent(self):
        self.assertEqual(apply_percent(200, 10), 180.0)

    def test_percent_rounds_to_cents(self):
        self.assertEqual(apply_percent(19.99, 10), 17.99)


if __name__ == "__main__":
    unittest.main()
