"""Opt-in API acceptance against a disposable PostgreSQL 17 schema."""
import os
import unittest
import uuid
from contextlib import contextmanager
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.database import PostgresConnection
from app.subscription_admin_api import make_subscription_admin_router
from test_subscription_admin_read import seed
from test_subscription_admin_api import BASE, owner_auth_fixture


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class SubscriptionAdminAPINativeTests(unittest.TestCase):
    def test_native_api_and_readiness(self):
        import psycopg
        from psycopg import sql
        from psycopg.rows import dict_row
        schema = "leafreef_qa_" + uuid.uuid4().hex
        with psycopg.connect(os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"], row_factory=dict_row) as conn:
            self.assertEqual(conn.info.dbname, "leafreef_subscription_qa")
            self.assertEqual(conn.info.server_version // 10000, 17)

            @contextmanager
            def db():
                yield PostgresConnection(conn)

            app = FastAPI()
            app.include_router(make_subscription_admin_router(db, owner_auth_fixture, lambda: True))
            client = TestClient(app)
            headers = {"Authorization": "test-owner"}
            with conn.transaction(force_rollback=True):
                conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                self.assertEqual(client.get(BASE + "/availability", headers=headers).json(), {"ready": False})
                seed(conn)
                self.assertEqual(client.get(BASE + "/availability", headers=headers).json(), {"ready": True})
                self.assertEqual(client.get(BASE, headers=headers).json()["items"][0]["remaining_halalas"], 2000)
                self.assertEqual(len(client.get(BASE + "/a/cycles/x/deliveries", headers=headers).json()), 2)
            self.assertIsNone(conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)).fetchone())
