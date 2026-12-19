"""Cart arithmetic."""


def total(items):
    """Sum of price * quantity over (price, quantity) pairs, rounded to cents."""
    return round(sum(price * qty for price, qty in items), 2)


def apply_percent(amount, percent):
    """Take `percent` percent off `amount`, rounded to cents."""
    percent = max(percent, 0)
    return round(amount * (100 - percent) / 100, 2)
