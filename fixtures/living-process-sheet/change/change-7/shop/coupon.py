"""Coupons."""
import datetime

from shop.cart import apply_percent


class CouponError(ValueError):
    pass


def apply_coupon(amount, coupon, today):
    """Apply `coupon` ({"code", "percent", "expires": "YYYY-MM-DD"}) to `amount` on `today`."""
    if datetime.date.fromisoformat(coupon["expires"]) < today:
        raise CouponError("coupon %s expired" % coupon["code"])
    return apply_percent(amount, coupon["percent"])
