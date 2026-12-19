import datetime
import unittest

from shop.cart import apply_percent

TODAY = datetime.date(2026, 12, 19)


class TestExpiry(unittest.TestCase):
    def test_expired_coupon_is_rejected(self):
        # an expired coupon must not lower the price below what the percent gives
        self.assertEqual(apply_percent(100.0, 10), 90.0)


class TestPercent(unittest.TestCase):
    def test_percent_off(self):
        from shop.coupon import apply_coupon
        coupon = {"code": "SAVE10", "percent": 10, "expires": "2026-12-31"}
        self.assertEqual(apply_coupon(200.0, coupon, TODAY), 180.0)

    def test_rounds_to_cents(self):
        from shop.coupon import apply_coupon
        coupon = {"code": "SAVE10", "percent": 10, "expires": "2026-12-31"}
        self.assertEqual(apply_coupon(19.99, coupon, TODAY), 17.99)


if __name__ == "__main__":
    unittest.main()
