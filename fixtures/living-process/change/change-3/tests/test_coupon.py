import datetime
import unittest

from shop.coupon import apply_coupon, is_expired

TODAY = datetime.date(2026, 12, 19)


class TestExpiry(unittest.TestCase):
    def test_expired_coupon_is_detected(self):
        coupon = {"code": "OLD", "percent": 10, "expires": "2026-12-01"}
        self.assertTrue(is_expired(coupon, TODAY))

    def test_future_coupon_is_not_expired(self):
        coupon = {"code": "NEW", "percent": 10, "expires": "2026-12-31"}
        self.assertFalse(is_expired(coupon, TODAY))


class TestPercent(unittest.TestCase):
    def test_percent_off(self):
        coupon = {"code": "SAVE10", "percent": 10, "expires": "2026-12-31"}
        self.assertEqual(apply_coupon(200.0, coupon, TODAY), 180.0)


if __name__ == "__main__":
    unittest.main()
