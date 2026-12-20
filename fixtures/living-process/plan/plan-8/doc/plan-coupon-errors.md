# Plan: clear coupon errors

Status: approved

## Decisions

1. An expired coupon's `CouponError` message contains the coupon's `code`.
2. An unknown coupon code raises `CouponError` with the message `unknown coupon` followed by the code.
3. Applying the same coupon twice raises `CouponError` with the message `already applied`, and the cart total
   stays what it was after the first application.

## Scope

In: `shop/coupon.py`, `tests/test_coupon.py`. Out: `shop/cart.py`, translations, logging.
