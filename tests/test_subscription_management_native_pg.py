"""Opt-in integration tests; disposable PostgreSQL 17 only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from contextlib import contextmanager
import os
import unittest
import uuid
from app.database import PostgresConnection
from app.subscription_admin_api import subscription_read_cursor
from app.subscription_activation import activate_first_cycle
from app.subscription_enrollment import enrollment_quote, enroll_pending_contract
from app.subscription_collection import record_collection
from app.subscription_renewal import renewal_preview, renew_cycle
from app.subscription_status_management import manage_contract_status
from app.subscription_dashboard import subscription_summary
from app.subscription_delivery_operations import advance_delivery
from test_subscription_enrollment import (
    SECRET, PRODUCTS, CITIES, TODAY, enrollment_fixture, request_for, acceptance_for,
)


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class ManagementNativeTests(unittest.TestCase):
    def test_full_lifecycle(self):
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

        @contextmanager
        def transaction():
            with connect() as conn, conn.transaction():
                select(conn)
                with subscription_read_cursor(PostgresConnection(conn)) as cursor:
                    yield cursor

        with connect() as setup, setup.transaction():
            setup.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            with connect() as setup, setup.transaction():
                select(setup)
                adapter = PostgresConnection(setup)
                rev = enrollment_fixture(adapter)
                request = request_for(rev)
                quote = enrollment_quote(adapter, request, PRODUCTS, CITIES, SECRET, today=TODAY)
                with subscription_read_cursor(adapter) as cursor:
                    cid = enroll_pending_contract(adapter,cursor,acceptance_for(request,quote),
                                                  PRODUCTS,CITIES,SECRET,today=TODAY)
                    address = {"city_id":"abha","address":"Synthetic destination"}
                    first = activate_first_cycle(cursor,cid,[date(2027,1,2),date(2027,1,4)],
                                                 address,confirmed=True,today=TODAY)
            with transaction() as cursor:
                preview = renewal_preview(cursor,cid,today=TODAY)
                self.assertEqual(preview["index"],1)
                self.assertEqual(preview["start_date"],"2027-01-09")
                with self.assertRaises(ValueError):
                    manage_contract_status(cursor,cid,"active","paused",confirmed=True)

            def renew(_):
                with transaction() as cursor:
                    return renew_cycle(cursor,cid,1,[date(2027,1,9),date(2027,1,11)],
                                       address,confirmed=True,today=TODAY)
            with ThreadPoolExecutor(max_workers=2) as pool:
                ids = list(pool.map(renew,range(2)))
            self.assertEqual(ids[0],ids[1])

            def collect(cycle):
                try:
                    with transaction() as cursor:
                        return record_collection(cursor,cycle,"shared-request",1000,receipt_verified=True)
                except ValueError:
                    return None
            with ThreadPoolExecutor(max_workers=2) as pool:
                payments = list(pool.map(collect,[first,ids[0]]))
            self.assertEqual(sum(p is not None for p in payments),1)
            with transaction() as cursor:
                summary = subscription_summary(cursor,today=TODAY)
                self.assertEqual(summary["due_halalas"],2*quote["total_halalas"])
                self.assertEqual(summary["collected_halalas"],1000)
                self.assertEqual(summary["remaining_halalas"],2*quote["total_halalas"]-1000)
                self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_cycles").fetchone(),(2,))
                self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_deliveries").fetchone(),(4,))
                self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_payments").fetchone(),(1,))
                deliveries = cursor.execute(
                    "SELECT id,cycle_id,contents_json,address_json FROM subscription_deliveries ORDER BY id"
                ).fetchall()
                cycle_snapshot = cursor.execute(
                    "SELECT * FROM subscription_cycles ORDER BY id").fetchall()
                payment_snapshot = cursor.execute(
                    "SELECT * FROM subscription_payments ORDER BY id").fetchall()
            delivery_id, cycle_id, _, _ = deliveries[0]

            def prepare(_):
                with transaction() as cursor:
                    return advance_delivery(cursor, cid, cycle_id, delivery_id,
                                            "scheduled", "preparing", confirmed=True)
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(list(pool.map(prepare, range(2))), ["preparing", "preparing"])

            with transaction() as cursor:
                with self.assertRaises(ValueError):
                    advance_delivery(cursor, cid, "wrong-cycle", delivery_id,
                                     "preparing", "delivering", confirmed=True)
                with self.assertRaises(ValueError):
                    manage_contract_status(cursor, cid, "active", "paused", confirmed=True)
                advance_delivery(cursor, cid, cycle_id, delivery_id,
                                 "preparing", "delivering", confirmed=True)
                with self.assertRaises(ValueError):
                    advance_delivery(cursor, cid, cycle_id, delivery_id,
                                     "scheduled", "preparing", confirmed=True)
            # A rolled-back state change must not survive or leave an event.
            with self.assertRaisesRegex(RuntimeError, "rollback rehearsal"):
                with transaction() as cursor:
                    advance_delivery(cursor, cid, cycle_id, delivery_id,
                                     "delivering", "delivered", confirmed=True)
                    raise RuntimeError("rollback rehearsal")

            with transaction() as cursor:
                self.assertEqual(cursor.execute(
                    "SELECT status FROM subscription_deliveries WHERE id=%s",
                    (delivery_id,)).fetchone(), ("delivering",))
                for did, cyid, _, _ in deliveries:
                    if did != delivery_id:
                        advance_delivery(cursor, cid, cyid, did,
                                         "scheduled", "preparing", confirmed=True)
                        advance_delivery(cursor, cid, cyid, did,
                                         "preparing", "delivering", confirmed=True)
                    advance_delivery(cursor, cid, cyid, did,
                                     "delivering", "delivered", confirmed=True)
                self.assertEqual(cursor.execute(
                    "SELECT COUNT(*) FROM subscription_events WHERE event_type LIKE 'delivery:%'"
                ).fetchone(), (12,))
                self.assertEqual(cursor.execute(
                    "SELECT id,cycle_id,contents_json,address_json FROM subscription_deliveries ORDER BY id"
                ).fetchall(), deliveries)
                self.assertEqual(cursor.execute("SELECT * FROM subscription_cycles ORDER BY id").fetchall(),
                                 cycle_snapshot)
                self.assertEqual(cursor.execute("SELECT * FROM subscription_payments ORDER BY id").fetchall(),
                                 payment_snapshot)
                self.assertEqual(manage_contract_status(cursor,cid,"active","paused",confirmed=True),"paused")
                self.assertEqual(manage_contract_status(cursor,cid,"paused","active",confirmed=True),"active")
                self.assertEqual(manage_contract_status(cursor,cid,"active","canceled",confirmed=True),"canceled")
                self.assertEqual(cursor.execute("SELECT COUNT(*) FROM subscription_payments").fetchone(),(1,))
        finally:
            with connect() as setup, setup.transaction():
                setup.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
