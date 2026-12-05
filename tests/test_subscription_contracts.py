import unittest
from datetime import date
from dataclasses import asdict
import json
from unittest.mock import Mock
from app.subscription_agreements import AgreementTerms
from app.subscription_contracts import create_contract, change_contract_status


class ContractCreationTests(unittest.TestCase):
    def setUp(self):
        self.terms = AgreementTerms("weekly", "Weekly", "weekly", 2, 5000, True, 0)
        self.anchor = date(2027, 1, 1)
        self.conn = Mock()

    def create(self):
        return create_contract(self.conn, "customer", "request", self.terms, self.anchor)

    def test_new_pending_and_event(self):
        self.conn.execute.return_value.fetchone.side_effect = [None, ("customer",)]
        result = self.create()
        self.assertEqual(len(result), 32)
        calls = self.conn.execute.call_args_list
        self.assertIn("pg_advisory_xact_lock", calls[0].args[0])
        self.assertIn("'pending'", calls[3].args[0])
        self.assertEqual(json.loads(calls[3].args[1][3]), asdict(self.terms))
        self.assertEqual(calls[4].args[1][1:3], (result, "created"))

    def test_replay(self):
        snapshot = json.dumps(asdict(self.terms), sort_keys=True, ensure_ascii=False)
        self.conn.execute.return_value.fetchone.return_value = ("existing", "customer", snapshot, self.anchor.isoformat())
        self.assertEqual(self.create(), "existing")
        self.assertEqual(self.conn.execute.call_count, 2)

    def test_conflict(self):
        self.conn.execute.return_value.fetchone.return_value = ("existing", "other", "{}", self.anchor.isoformat())
        with self.assertRaises(ValueError):
            self.create()
        self.assertEqual(self.conn.execute.call_count, 2)

    def test_missing_customer(self):
        self.conn.execute.return_value.fetchone.side_effect = [None, None]
        with self.assertRaises(ValueError):
            self.create()
        self.assertEqual(self.conn.execute.call_count, 3)


class ContractStatusTests(unittest.TestCase):
    def test_success(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ("contract",)
        change_contract_status(conn, "contract", "active", "paused")
        calls = conn.execute.call_args_list
        self.assertIn("pg_advisory_xact_lock", calls[0].args[0])
        self.assertEqual(calls[1].args[1], ("paused", "contract", "active"))
        self.assertEqual(calls[2].args[1][1:3], ("contract", "active:paused"))

    def test_stale(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = None
        with self.assertRaises(ValueError):
            change_contract_status(conn, "contract", "active", "paused")
        self.assertEqual(conn.execute.call_count, 2)

    def test_terminal(self):
        conn = Mock()
        with self.assertRaises(ValueError):
            change_contract_status(conn, "contract", "canceled", "active")
        conn.execute.assert_not_called()
