"""Opt-in transactional and concurrent enrollment checks on PostgreSQL 17."""
from concurrent.futures import ThreadPoolExecutor
import os
import unittest
import uuid

from app.database import PostgresConnection
from app.subscription_admin_api import subscription_read_cursor
from app.subscription_enrollment import enrollment_quote, enroll_pending_contract
from app.subscription_enrollment_api import subscription_enrollment_ready
from test_subscription_enrollment import (
    SECRET, PRODUCTS, CITIES, TODAY, enrollment_fixture, request_for,
    acceptance_for, save_offer,
)


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class EnrollmentNativeTests(unittest.TestCase):
    def connection(self):
        import psycopg
        from psycopg.rows import dict_row
        conn = psycopg.connect(os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"], row_factory=dict_row)
        self.assertEqual(conn.info.dbname, "leafreef_subscription_qa")
        self.assertEqual(conn.info.server_version // 10000, 17)
        return conn

    def select_schema(self, conn, schema):
        from psycopg import sql
        conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
        conn.execute("SET LOCAL lock_timeout='5s'")
        conn.execute("SET LOCAL statement_timeout='10s'")

    def test_native_pending_and_rollback(self):
        from psycopg import sql
        schema = "leafreef_qa_" + uuid.uuid4().hex
        with self.connection() as conn:
            with conn.transaction(force_rollback=True):
                conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                self.select_schema(conn, schema)
                adapter = PostgresConnection(conn)
                with subscription_read_cursor(adapter) as cursor:
                    self.assertFalse(subscription_enrollment_ready(cursor))
                rev = enrollment_fixture(adapter)
                with subscription_read_cursor(adapter) as cursor:
                    self.assertTrue(subscription_enrollment_ready(cursor))
                    request = request_for(rev)
                    quote = enrollment_quote(adapter, request, PRODUCTS, CITIES, SECRET, today=TODAY)
                    accepted = acceptance_for(request, quote)
                    cid = enroll_pending_contract(adapter, cursor, accepted, PRODUCTS, CITIES, SECRET, today=TODAY)
                    save_offer(adapter, 6000)
                    self.assertEqual(enroll_pending_contract(adapter, cursor, accepted, PRODUCTS, CITIES, SECRET, today=TODAY), cid)
                    self.assertEqual(cursor.execute("SELECT status FROM subscription_contracts").fetchone(), ("pending",))
                    self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_events").fetchone(), (2,))
                    self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_payments").fetchone(), (0,))
            self.assertIsNone(conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)).fetchone())

    def test_concurrent_customer_reuse(self):
        from psycopg import sql
        schema = "leafreef_qa_" + uuid.uuid4().hex
        with self.connection() as setup:
            with setup.transaction():
                setup.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                self.select_schema(setup, schema)
                rev = enrollment_fixture(PostgresConnection(setup))
            try:
                def enroll(key):
                    with self.connection() as conn:
                        with conn.transaction():
                            self.select_schema(conn, schema)
                            adapter = PostgresConnection(conn)
                            request = request_for(rev, request_id=key)
                            quote = enrollment_quote(adapter, request, PRODUCTS, CITIES, SECRET, today=TODAY)
                            with subscription_read_cursor(adapter) as cursor:
                                return enroll_pending_contract(adapter, cursor, acceptance_for(request, quote),
                                                               PRODUCTS, CITIES, SECRET, today=TODAY)
                with ThreadPoolExecutor(max_workers=3) as pool:
                    ids = list(pool.map(enroll, ["one", "one", "two"]))
                self.assertEqual(ids[0], ids[1])
                self.assertNotEqual(ids[0], ids[2])
                with setup.transaction():
                    self.select_schema(setup, schema)
                    with subscription_read_cursor(PostgresConnection(setup)) as cursor:
                        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_customers").fetchone(), (1,))
                        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_contracts").fetchone(), (2,))
                        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_events").fetchone(), (4,))
            finally:
                with setup.transaction():
                    setup.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
