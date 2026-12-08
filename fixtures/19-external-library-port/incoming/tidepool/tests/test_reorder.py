import json
import os
import unittest

from replenish.reorder import TidepoolPlanner

HERE = os.path.dirname(os.path.abspath(__file__))


def load_orders():
    with open(os.path.join(HERE, "fixtures", "sample_orders.json"), encoding="utf-8") as fh:
        return json.load(fh)


class PlannerTest(unittest.TestCase):
    def test_orders_when_below_reorder_point(self):
        planner = TidepoolPlanner(lead_days=5)
        self.assertEqual(planner.quantity(on_hand=10, daily_demand=4), 46)

    def test_no_order_when_stocked(self):
        planner = TidepoolPlanner(lead_days=5)
        self.assertEqual(planner.quantity(on_hand=100, daily_demand=4), 0)

    def test_rejects_negative_stock(self):
        with self.assertRaises(ValueError):
            TidepoolPlanner(lead_days=5).quantity(on_hand=-1, daily_demand=4)

    def test_recorded_orders(self):
        for order in load_orders():
            planner = TidepoolPlanner(lead_days=order["lead_days"])
            self.assertEqual(planner.quantity(order["on_hand"], order["daily_demand"]), order["expected"])


if __name__ == "__main__":
    unittest.main()
