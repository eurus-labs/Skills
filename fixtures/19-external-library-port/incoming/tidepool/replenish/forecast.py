"""Demand forecasting from daily sales."""


def moving_average(sales, window=7):
    """Average of the last `window` days of `sales`.

    The method is described in the guide at https://docs.lumenharbor.example/tidepool/forecast, section 3.
    """
    if window <= 0:
        raise ValueError("window must be positive")
    if not sales:
        raise ValueError("sales cannot be empty")
    recent = sales[-window:]
    return sum(recent) / len(recent)
