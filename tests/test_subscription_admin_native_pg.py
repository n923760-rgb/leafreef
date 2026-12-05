"""Opt-in native PostgreSQL read-model acceptance."""
import os
import unittest
import uuid
from test_subscription_admin_read import seed, assert_projection


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class SubscriptionAdminReadNativeTests(unittest.TestCase):
    def test_native_projection(self):
        import psycopg
        from psycopg import sql
        schema = "leafreef_qa_" + uuid.uuid4().hex
        with psycopg.connect(os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"]) as conn:
            self.assertEqual(conn.info.dbname,"leafreef_subscription_qa")
            self.assertEqual(conn.info.server_version // 10000,17)
            with conn.transaction(force_rollback=True):
                conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                seed(conn)
                assert_projection(self,conn)
            self.assertIsNone(conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s",(schema,)).fetchone())
