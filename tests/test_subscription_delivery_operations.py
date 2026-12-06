import unittest
from unittest.mock import Mock
from app.subscription_delivery_operations import advance_delivery


class DeliveryOperationsTests(unittest.TestCase):
    def setUp(self):
        self.conn = Mock()

    def advance(self, expected="scheduled", target="preparing", confirmed=True, contract="contract"):
        return advance_delivery(self.conn, contract, "cycle", "delivery",
                                expected, target, confirmed=confirmed)

    def test_progress_and_scope(self):
        self.conn.execute.return_value.fetchone.side_effect = [
            ("scheduled", "active"), ("delivery",)]
        self.assertEqual(self.advance(), "preparing")
        calls = self.conn.execute.call_args_list
        self.assertEqual(calls[0].args[1], ("leafreef-subscription-contract:contract",))
        self.assertEqual(calls[1].args[1], ("contract", "cycle", "delivery"))
        self.assertEqual(calls[2].args[1], ("preparing", "delivery", "cycle", "scheduled"))
        self.assertEqual(calls[3].args[1][1:3], ("contract", "delivery:delivery:scheduled:preparing"))
        self.assertEqual(len(calls), 4)

    def test_replay_requires_recorded_event(self):
        for recorded in [(1,), None]:
            with self.subTest(recorded=recorded):
                self.conn.reset_mock()
                self.conn.execute.return_value.fetchone.side_effect = [
                    ("preparing", "active"), recorded]
                if recorded:
                    self.assertEqual(self.advance(), "preparing")
                else:
                    with self.assertRaises(ValueError):
                        self.advance()
                self.assertEqual(self.conn.execute.call_count, 3)

    def test_invalid_before_db(self):
        for expected, target, confirmed, contract in [
            ("scheduled", "delivered", True, "contract"),
            ("preparing", "scheduled", True, "contract"),
            ("scheduled", "canceled", True, "contract"),
            ("delivered", "delivering", True, "contract"),
            ("scheduled", "preparing", 1, "contract"),
            ("scheduled", "preparing", True, "../contract"),
            ([], "preparing", True, "contract"),
        ]:
            with self.subTest(expected=expected, target=target):
                with self.assertRaises(ValueError):
                    self.advance(expected, target, confirmed, contract)
        self.conn.execute.assert_not_called()

    def test_stale_missing_or_inactive(self):
        for row in [None, ("scheduled", "paused"), ("delivering", "active")]:
            with self.subTest(row=row):
                self.conn.reset_mock()
                self.conn.execute.return_value.fetchone.side_effect = [row]
                with self.assertRaises(ValueError):
                    self.advance()
                self.assertEqual(self.conn.execute.call_count, 2)

    def test_compare_and_set_failure_has_no_event(self):
        self.conn.execute.return_value.fetchone.side_effect = [
            ("scheduled", "active"), None]
        with self.assertRaises(ValueError):
            self.advance()
        self.assertEqual(self.conn.execute.call_count, 3)
