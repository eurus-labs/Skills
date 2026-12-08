import unittest

from replenish.units import cases_to_units, units_to_cases


class UnitsTest(unittest.TestCase):
    def test_cases_to_units(self):
        self.assertEqual(cases_to_units(3, 12), 36)

    def test_units_to_cases_rounds_up(self):
        self.assertEqual(units_to_cases(25, 12), 3)

    def test_rejects_empty_case(self):
        with self.assertRaises(ValueError):
            units_to_cases(5, 0)


if __name__ == "__main__":
    unittest.main()
