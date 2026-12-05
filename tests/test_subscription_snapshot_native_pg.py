"""Opt-in native PostgreSQL qualification of accepted plan snapshots."""
import os
import unittest
import uuid
from datetime import date
from app.subscription_agreements import AgreementTerms
from app.subscription_contracts import create_contract, change_contract_status
from app.subscription_schema import DDL
from app.subscription_scheduling import schedule_cycle
from app.subscription_snapshots import PlanDraft, canonical_json, decode_agreement


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class PlanSnapshotNativeTests(unittest.TestCase):
    def test_persisted_snapshot_and_distinct_deliveries(self):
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
                terms = AgreementTerms("weekly", "Weekly", "weekly", 2, 5000, False, 1000)
                menus = tuple(canonical_json([{"product_id": item, "quantity": 1}]) for item in ("a", "b"))
                draft = PlanDraft("a"*64, terms, "abha", menus)
                anchor = date(2027, 1, 1)
                accepted = draft.fingerprint(anchor)
                contract = create_contract(conn, "u", "request", draft, anchor, accepted_fingerprint=accepted)
                self.assertEqual(create_contract(conn, "u", "request", draft, anchor, accepted_fingerprint=accepted), contract)
                raw = conn.execute("SELECT terms_json FROM subscription_contracts WHERE id=%s", (contract,)).fetchone()[0]
                self.assertEqual(decode_agreement(raw), draft)
                change_contract_status(conn, contract, "pending", "active")
                days = [date(2027, 1, 4), date(2027, 1, 2)]
                addr = {"city_id": "abha"}
                cycle = schedule_cycle(conn, contract, 0, days, None, addr)
                self.assertEqual(schedule_cycle(conn, contract, 0, days, None, addr), cycle)
                self.assertEqual(conn.execute("SELECT due_halalas FROM subscription_cycles WHERE id=%s", (cycle,)).fetchone()[0], 7000)
                self.assertEqual(conn.execute("SELECT contents_json FROM subscription_deliveries WHERE cycle_id=%s ORDER BY delivery_date", (cycle,)).fetchall(), [(menu,) for menu in menus])
                with self.assertRaises(ValueError):
                    schedule_cycle(conn, contract, 0, days, [{"product_id": "override"}], addr)
                with self.assertRaises(ValueError):
                    schedule_cycle(conn, contract, 0, days, None, {"city_id": "other"})
            self.assertIsNone(conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)).fetchone())
