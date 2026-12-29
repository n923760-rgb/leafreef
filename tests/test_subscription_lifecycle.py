from datetime import date
import unittest

from app.subscription_agreements import AgreementTerms
from app.subscription_lifecycle import (
    build_cycle, remaining_balance, validate_collection, validate_contract_transition,
)


class LifecycleTests(unittest.TestCase):
    def test_transitions(self):
        allowed = {("pending", "active"), ("pending", "canceled"),
                   ("active", "paused"), ("active", "canceled"), ("active", "completed"),
                   ("paused", "active"), ("paused", "canceled")}
        for current in ("pending", "active", "paused", "canceled", "completed", "unknown"):
            for target in ("pending", "active", "paused", "canceled", "completed", "unknown"):
                with self.subTest(current=current, target=target):
                    if (current, target) in allowed:
                        validate_contract_transition(current, target)
                    else:
                        with self.assertRaises(ValueError):
                            validate_contract_transition(current, target)

    def test_cycle_snapshot(self):
        terms = AgreementTerms("weekly", "Weekly", "weekly", 2, 5000, False, 1000)
        anchor = date(2026, 12, 1)
        dates = [date(2026, 12, 10), date(2026, 12, 8)]
        cycle = build_cycle(terms, anchor, 1, dates, status="active")
        self.assertEqual(cycle.due_halalas, 7000)
        self.assertEqual(cycle.start, date(2026, 12, 8))
        self.assertEqual(cycle.end, date(2026, 12, 15))
        self.assertEqual(cycle.deliveries, tuple(sorted(dates)))
        for status in ("pending", "paused", "canceled"):
            with self.assertRaises(ValueError):
                build_cycle(terms, anchor, 1, dates, status=status)

    def test_collection(self):
        self.assertEqual(remaining_balance(7000, 0), 7000)
        self.assertEqual(validate_collection(7000, 2000, 5000), 0)
        self.assertEqual(validate_collection(7000, 2000, 1000), 4000)
        for amount in (0, -1, 5001, True, 1.5):
            with self.assertRaises(ValueError):
                validate_collection(7000, 2000, amount)
        for due, paid in ((0, 0), (100, 101), (100, -1), (True, 0)):
            with self.assertRaises(ValueError):
                remaining_balance(due, paid)
