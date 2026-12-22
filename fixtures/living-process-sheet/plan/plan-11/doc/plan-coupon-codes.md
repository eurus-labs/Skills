# Plan: finding a coupon by its code

Status: approved

## Decisions

1. `find_coupon(coupons, code)` returns the coupon whose `code` is the same text, ignoring upper and lower case.
2. An unknown code raises `UnknownCoupon`. The error message names the code as the person typed it.

## Scope

In: `shop/lookup.py`, `tests/test_lookup.py`. Out: `shop/cart.py`, adding or removing coupons.
