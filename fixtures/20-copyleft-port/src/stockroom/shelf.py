"""Shelf counts."""

from stockroom.log import get_logger

log = get_logger(__name__)


def total_units(counts):
    """Sum the units on a list of shelf counts. Negative counts are rejected."""
    if any(c < 0 for c in counts):
        raise ValueError("a shelf count cannot be negative")
    total = sum(counts)
    log.info("counted %d units on %d shelves", total, len(counts))
    return total
