"""Opt-in concurrent collection test, restricted to disposable PostgreSQL."""
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app.subscription_schema import DDL
from app.subscription_collection import record_collection


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class CollectionNativeTests(unittest.TestCase):
    def test_concurrent_collection_and_replay(self):
        import psycopg
        from psycopg import sql
        dsn = os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"]
        schema = "leafreef_qa_" + uuid.uuid4().hex
        with psycopg.connect(dsn, autocommit=True) as admin:
            self.assertEqual(admin.info.dbname, "leafreef_subscription_qa")
            self.assertEqual(admin.info.server_version // 10000, 17)
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            try:
                admin.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                for statement in DDL:
                    admin.execute(statement)
                admin.execute("INSERT INTO subscription_customers VALUES ('u','Test','000','now')")
                admin.execute("INSERT INTO subscription_contracts VALUES ('c','u','r','{}','2027-01-01','active','now')")
                admin.execute("INSERT INTO subscription_cycles VALUES ('p','c',0,'2027-01-01','2027-02-01',1000)")
                barrier = Barrier(2)

                def collect(request):
                    with psycopg.connect(dsn) as conn:
                        conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                        conn.execute("SET LOCAL statement_timeout='10s'")
                        conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                        barrier.wait(timeout=10)
                        try:
                            return record_collection(conn, "p", request, 700, receipt_verified=True)
                        except ValueError as exc:
                            if str(exc) != "Collection exceeds balance or is invalid":
                                raise
                            return None

                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(collect, ("a", "b")))
                self.assertEqual(sum(result is not None for result in results), 1)
                payment_id, request = admin.execute(
                    "SELECT id,request_id FROM subscription_payments").fetchone()
                with psycopg.connect(dsn) as conn:
                    conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                    self.assertEqual(record_collection(conn, "p", request, 700, receipt_verified=True), payment_id)
                    record_collection(conn, "p", "remaining", 300, receipt_verified=True)
                self.assertEqual(admin.execute("SELECT count(*),sum(amount_halalas) FROM subscription_payments").fetchone(), (2, 1000))
            finally:
                admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
