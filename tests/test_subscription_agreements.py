import unittest
from dataclasses import FrozenInstanceError, replace
from app.subscription_agreements import AgreementTerms


class AgreementTermsTests(unittest.TestCase):
    def setUp(self):
        self.terms = AgreementTerms("weekly", "Weekly box", "weekly", 2, 5000, False, 1000)

    def test_total(self):
        self.assertEqual(self.terms.total_halalas, 7000)

    def test_included_delivery(self):
        self.assertEqual(replace(self.terms, delivery_included=True,
                                 delivery_fee_halalas=0).total_halalas, 5000)
        with self.assertRaises(ValueError):
            replace(self.terms, delivery_included=True)

    def test_immutable(self):
        with self.assertRaises(FrozenInstanceError):
            self.terms.price_halalas = 1

    def test_invalid_values(self):
        for changes in ({"price_halalas": True}, {"price_halalas": 0},
                        {"delivery_fee_halalas": -1}, {"deliveries": 8},
                        {"cadence": "daily"}, {"delivery_included": 1},
                        {"plan_id": ""}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.terms, **changes)

    def test_monthly_limit(self):
        self.assertEqual(replace(self.terms, cadence="monthly", deliveries=28).deliveries, 28)
        with self.assertRaises(ValueError):
            replace(self.terms, cadence="monthly", deliveries=29)
