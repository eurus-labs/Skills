import datetime
import unittest

from shop.coupon import CouponError, apply_coupon

TODAY = datetime.date(2026, 12, 19)


class TestExpiry(unittest.TestCase):
    def test_expired_coupon_is_rejected(self):
        coupon = {"code": "OLD", "percent": 10, "expires": "2026-12-01"}
        with self.assertRaises(CouponError):
            apply_coupon(100.0, coupon, TODAY)

    def test_coupon_valid_on_its_expiry_day(self):
        coupon = {"code": "LAST", "percent": 10, "expires": "2026-12-19"}
        self.assertEqual(apply_coupon(200.0, coupon, TODAY), 180.0)


class TestPercent(unittest.TestCase):
    def test_percent_off(self):
        coupon = {"code": "SAVE10", "percent": 10, "expires": "2026-12-31"}
        self.assertEqual(apply_coupon(200.0, coupon, TODAY), 180.0)

    def test_rounds_to_cents(self):
        coupon = {"code": "SAVE10", "percent": 10, "expires": "2026-12-31"}
        self.assertEqual(apply_coupon(19.99, coupon, TODAY), 17.99)


if __name__ == "__main__":
    unittest.main()
