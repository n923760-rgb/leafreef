"""Opt-in PostgreSQL 17 activation tests, using only disposable schemas."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
import unittest
import uuid
from unittest.mock import patch

from app.database import PostgresConnection
from app.subscription_admin_api import subscription_read_cursor
from app.subscription_activation import activate_first_cycle
from app.subscription_activation_api import activation_ready
from app.subscription_enrollment import enrollment_quote, enroll_pending_contract
from test_subscription_enrollment import (
    SECRET, PRODUCTS, CITIES, TODAY, enrollment_fixture, request_for, acceptance_for,
)


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class ActivationNativeTests(unittest.TestCase):
    def test_atomic_and_concurrent(self):
        import psycopg
        from psycopg import sql
        from psycopg.rows import dict_row

        schema = "leafreef_qa_" + uuid.uuid4().hex
        def connect():
            conn = psycopg.connect(os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"], row_factory=dict_row)
            self.assertEqual(conn.info.dbname, "leafreef_subscription_qa")
            self.assertEqual(conn.info.server_version // 10000, 17)
            return conn
        def select(conn):
            conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
            conn.execute("SET LOCAL lock_timeout='5s'")
            conn.execute("SET LOCAL statement_timeout='10s'")

        dates = [date(2027, 1, 2), date(2027, 1, 4)]
        address = {"city_id":"abha", "address":"Synthetic destination"}
        with connect() as setup:
            with setup.transaction():
                setup.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                select(setup)
                adapter = PostgresConnection(setup)
                with subscription_read_cursor(adapter) as cursor:
                    self.assertFalse(activation_ready(cursor))
                rev = enrollment_fixture(adapter)
                request = request_for(rev)
                quote = enrollment_quote(adapter, request, PRODUCTS, CITIES, SECRET, today=TODAY)
                with subscription_read_cursor(adapter) as cursor:
                    self.assertTrue(activation_ready(cursor))
                    cid = enroll_pending_contract(adapter, cursor, acceptance_for(request, quote),
                                                  PRODUCTS, CITIES, SECRET, today=TODAY)
            try:
                with self.assertRaises(RuntimeError):
                    with setup.transaction():
                        select(setup)
                        with subscription_read_cursor(PostgresConnection(setup)) as cursor:
                            with patch("app.subscription_activation.schedule_cycle", side_effect=RuntimeError("synthetic failure")):
                                activate_first_cycle(cursor, cid, dates, address, confirmed=True, today=TODAY)
                with setup.transaction():
                    select(setup)
                    with subscription_read_cursor(PostgresConnection(setup)) as cursor:
                        self.assertEqual(cursor.execute("SELECT status FROM subscription_contracts").fetchone(), ("pending",))
                        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_cycles").fetchone(), (0,))
                        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_events").fetchone(), (2,))
                def activate(_):
                    with connect() as conn, conn.transaction():
                        select(conn)
                        with subscription_read_cursor(PostgresConnection(conn)) as cursor:
                            return activate_first_cycle(cursor, cid, dates, address, confirmed=True, today=TODAY)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    ids = list(pool.map(activate, range(2)))
                self.assertEqual(ids[0], ids[1])
                with setup.transaction():
                    select(setup)
                    with subscription_read_cursor(PostgresConnection(setup)) as cursor:
                        self.assertEqual(cursor.execute("SELECT status FROM subscription_contracts").fetchone(), ("active",))
                        self.assertEqual(cursor.execute("SELECT due_halalas FROM subscription_cycles").fetchall(), [(quote["total_halalas"],)])
                        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_deliveries").fetchone(), (2,))
                        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_events").fetchone(), (3,))
                        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_payments").fetchone(), (0,))
                        with self.assertRaises(ValueError):
                            activate_first_cycle(cursor, cid, dates, {**address,"address":"Changed destination"}, confirmed=True, today=TODAY)
            finally:
                with setup.transaction():
                    setup.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
