import unittest
from datetime import date
from app.subscription_cycles import cycle_boundary, validate_deliveries


class SubscriptionCycleTests(unittest.TestCase):
    def test_month_end_no_drift(self):
        anchor = date(2027, 1, 31)
        self.assertEqual(cycle_boundary(anchor, "monthly", 1), date(2027, 2, 28))
        self.assertEqual(cycle_boundary(anchor, "monthly", 2), date(2027, 3, 31))

    def test_leap_year(self):
        self.assertEqual(cycle_boundary(date(2028, 1, 31), "monthly", 1),
                         date(2028, 2, 29))

    def test_weekly_year_boundary(self):
        self.assertEqual(cycle_boundary(date(2026, 12, 29), "weekly", 1),
                         date(2027, 1, 5))

    def test_delivery_dates_sorted(self):
        anchor = date(2027, 1, 1)
        self.assertEqual(validate_deliveries(anchor, "weekly", 0, 2,
                         [date(2027, 1, 7), anchor]), (anchor, date(2027, 1, 7)))

    def test_invalid_deliveries(self):
        anchor = date(2027, 1, 1)
        for dates in ([anchor, anchor], [anchor, date(2027, 1, 8)], [anchor]):
            with self.assertRaises(ValueError):
                validate_deliveries(anchor, "weekly", 0, 2, dates)

    def test_invalid_cadence_and_index(self):
        for cadence, index in (("daily", 0), ("weekly", -1), ("weekly", True)):
            with self.assertRaises(ValueError):
                cycle_boundary(date(2027, 1, 1), cadence, index)
