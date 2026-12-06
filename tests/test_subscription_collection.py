import unittest
from unittest.mock import Mock
from app.subscription_collection import record_collection


class CollectionTests(unittest.TestCase):
    def connection(self, *rows):
        conn = Mock()
        conn.execute.return_value.fetchone.side_effect = rows
        return conn

    def test_verified_insert(self):
        conn = self.connection(None, (7000,), (2000,))
        result = record_collection(conn, "cycle", "request", 5000, receipt_verified=True)
        self.assertEqual(len(result), 32)
        self.assertIn("pg_advisory_xact_lock", conn.execute.call_args_list[0].args[0])
        self.assertEqual(conn.execute.call_args_list[0].args[1], ("leafreef-subscription-payment-request:request",))
        self.assertEqual(conn.execute.call_args_list[1].args[1], ("leafreef-subscription-cycle:cycle",))
        self.assertIn("INSERT INTO subscription_payments", conn.execute.call_args.args[0])

    def test_replay(self):
        conn = self.connection(("existing", "cycle", 5000))
        self.assertEqual(record_collection(conn, "cycle", "request", 5000,
                                           receipt_verified=True), "existing")
        self.assertEqual(conn.execute.call_count, 3)

    def test_conflict(self):
        conn = self.connection(("existing", "other", 5000))
        with self.assertRaises(ValueError):
            record_collection(conn, "cycle", "request", 5000, receipt_verified=True)
        self.assertEqual(conn.execute.call_count, 3)

    def test_overpayment(self):
        conn = self.connection(None, (7000,), (2000,))
        with self.assertRaises(ValueError):
            record_collection(conn, "cycle", "request", 5001, receipt_verified=True)
        self.assertEqual(conn.execute.call_count, 5)

    def test_unverified(self):
        conn = Mock()
        with self.assertRaises(ValueError):
            record_collection(conn, "cycle", "request", 5000, receipt_verified=False)
        conn.execute.assert_not_called()
