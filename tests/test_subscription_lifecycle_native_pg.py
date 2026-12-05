"""Opt-in end-to-end lifecycle acceptance on disposable PostgreSQL 17."""
import os
import unittest
import uuid
from datetime import date

from app.subscription_agreements import AgreementTerms
from app.subscription_contracts import create_contract, change_contract_status
from app.subscription_scheduling import schedule_cycle
from app.subscription_collection import record_collection
from app.subscription_schema import DDL


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class LifecycleNativeTests(unittest.TestCase):
    def test_complete_lifecycle(self):
        import psycopg
        from psycopg import sql
        schema = "leafreef_qa_" + uuid.uuid4().hex
        with psycopg.connect(os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"]) as conn:
            self.assertEqual(conn.info.dbname, "leafreef_subscription_qa")
            self.assertEqual(conn.info.server_version // 10000, 17)
            with conn.transaction(force_rollback=True):
                conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                for statement in DDL:
                    conn.execute(statement)
                conn.execute("INSERT INTO subscription_customers VALUES ('u','Synthetic','000','now')")
                terms = AgreementTerms("monthly", "Monthly", "monthly", 2, 5000, False, 1000)
                anchor = date(2027, 1, 31)
                contract = create_contract(conn, "u", "request", terms, anchor)
                self.assertEqual(create_contract(conn, "u", "request", terms, anchor), contract)
                days = [date(2027, 2, 1), date(2027, 2, 15)]
                items, address = [{"item": "synthetic"}], {"city": "Abha"}
                with self.assertRaises(ValueError):
                    schedule_cycle(conn, contract, 0, days, items, address)
                change_contract_status(conn, contract, "pending", "active")
                cycle = schedule_cycle(conn, contract, 0, days, items, address)
                self.assertEqual(schedule_cycle(conn, contract, 0, days, items, address), cycle)
                self.assertEqual(conn.execute("SELECT due_halalas,end_date FROM subscription_cycles WHERE id=%s", (cycle,)).fetchone(), (7000, "2027-02-28"))
                payment = record_collection(conn, cycle, "payment", 7000, receipt_verified=True)
                self.assertEqual(record_collection(conn, cycle, "payment", 7000, receipt_verified=True), payment)
                change_contract_status(conn, contract, "active", "paused")
                next_days = [date(2027, 3, 1), date(2027, 3, 15)]
                with self.assertRaises(ValueError):
                    schedule_cycle(conn, contract, 1, next_days, items, address)
                change_contract_status(conn, contract, "paused", "active")
                schedule_cycle(conn, contract, 1, next_days, items, address)
                change_contract_status(conn, contract, "active", "canceled")
                with self.assertRaises(ValueError):
                    change_contract_status(conn, contract, "canceled", "active")
                self.assertEqual(conn.execute("SELECT count(*) FROM subscription_contracts").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM subscription_cycles").fetchone()[0], 2)
                self.assertEqual(conn.execute("SELECT count(*) FROM subscription_deliveries").fetchone()[0], 4)
                self.assertEqual(conn.execute("SELECT sum(amount_halalas) FROM subscription_payments").fetchone()[0], 7000)
                self.assertEqual(conn.execute("SELECT count(*) FROM subscription_events").fetchone()[0], 5)
            self.assertIsNone(conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)).fetchone())
