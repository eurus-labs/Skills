# Plan: coupons with a minimum amount

Status: approved

## Decisions

1. `apply_minimum(amount, percent, minimum)` takes `percent` percent off an `amount` of at least `minimum`, rounded to cents.
2. An `amount` below `minimum` is returned unchanged.

## Scope

In: `shop/minimum.py`. Out: `shop/cart.py`, stacking coupons.
