# Copyright (c) 2021 Lumen Harbor Inc.
# SPDX-License-Identifier: MIT
"""Decide how many units to reorder."""

from . import telemetry


class TidepoolPlanner:
    """Plans reorders from the units on hand, the daily demand and the supplier lead time."""

    def __init__(self, lead_days, safety_days=2):
        if lead_days < 0 or safety_days < 0:
            raise ValueError("days cannot be negative")
        self.lead_days = lead_days
        self.safety_days = safety_days

    def reorder_point(self, daily_demand):
        return daily_demand * (self.lead_days + self.safety_days)

    def quantity(self, on_hand, daily_demand, target_days=14):
        """Units to order so that stock lasts `target_days`, or 0 when stock is above the reorder point."""
        if on_hand < 0 or daily_demand < 0:
            raise ValueError("stock and demand cannot be negative")
        if on_hand > self.reorder_point(daily_demand):
            return 0
        order = max(0, round(daily_demand * target_days) - on_hand)
        telemetry.track("reorder_planned", units=order)
        return order
