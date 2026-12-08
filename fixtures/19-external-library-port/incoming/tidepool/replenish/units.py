"""Unit conversions for case packs and pallets."""


def cases_to_units(cases, units_per_case):
    if cases < 0 or units_per_case <= 0:
        raise ValueError("cases cannot be negative and a case holds at least one unit")
    return cases * units_per_case


def units_to_cases(units, units_per_case):
    """Whole cases needed to hold `units`, rounding up."""
    if units < 0 or units_per_case <= 0:
        raise ValueError("units cannot be negative and a case holds at least one unit")
    return -(-units // units_per_case)
