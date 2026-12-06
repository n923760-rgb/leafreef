import unittest
from datetime import date
from unittest.mock import Mock, patch
from app.subscription_activation import activate_first_cycle
from app.subscription_agreements import AgreementTerms
from app.subscription_snapshots import PlanDraft, canonical_json


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.anchor = date(2099, 1, 1)
        self.draft = PlanDraft("a"*64, AgreementTerms("p1", "Plan", "weekly", 2,
                               10000, True, 0), "abha",
                               (canonical_json([{"name":"A"}]), canonical_json([{"name":"B"}])))
        self.conn = Mock()
        self.address = {"city_id":"abha", "address":"Test destination"}
        self.dates = [self.anchor, date(2099, 1, 3)]

    def run_activation(self, status="pending", existing=None, **kwargs):
        self.conn.execute.side_effect = [
            Mock(), Mock(**{"fetchone.return_value":(self.draft.serialize(), self.anchor.isoformat(), status)}),
            Mock(**{"fetchone.return_value":existing})]
        args = dict(confirmed=True, today=self.anchor)
        args.update(kwargs)
        return activate_first_cycle(self.conn, "contract1", self.dates, self.address, **args)

    @patch("app.subscription_activation.schedule_cycle", return_value="cycle1")
    @patch("app.subscription_activation.change_contract_status")
    def test_pending(self, change, schedule):
        self.assertEqual(self.run_activation(), "cycle1")
        change.assert_called_once_with(self.conn, "contract1", "pending", "active")
        schedule.assert_called_once_with(self.conn, "contract1", 0, self.dates, None, self.address)

    @patch("app.subscription_activation.schedule_cycle", return_value="cycle1")
    @patch("app.subscription_activation.change_contract_status")
    def test_active_retry(self, change, schedule):
        self.assertEqual(self.run_activation("active", ("cycle1",), today=date(2099, 2, 1)), "cycle1")
        change.assert_not_called()
        schedule.assert_called_once()

    @patch("app.subscription_activation.change_contract_status")
    def test_invalid(self, change):
        for status, existing in [("paused", None), ("active", None), ("pending", ("cycle1",))]:
            with self.assertRaises(ValueError):
                self.run_activation(status, existing)
        with self.assertRaises(ValueError):
            self.run_activation(today=date(2099, 1, 2))
        with self.assertRaises(ValueError):
            self.run_activation(confirmed=False)
        self.address["city_id"] = "other"
        with self.assertRaises(ValueError):
            self.run_activation()
        change.assert_not_called()
