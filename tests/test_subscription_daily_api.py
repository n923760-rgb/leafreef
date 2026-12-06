"""Read-only owner API acceptance for the work queue."""
from contextlib import contextmanager
import os
import sqlite3
import unittest
from unittest.mock import patch
import uuid

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from app.subscription_admin_api import make_subscription_admin_router
from test_subscription_daily_operations import Cursor, populate, delivery, line

PATH = "/api/admin/subscription-contracts/daily-operations?day=2027-01-06"
HEADERS = {"Authorization": "owner"}


def auth(authorization: str | None = Header(None)):
    if authorization != "owner":
        raise HTTPException(401)


def client_for(db, enabled):
    app = FastAPI()
    app.include_router(make_subscription_admin_router(db, auth, enabled))
    return TestClient(app)


class DailyOperationsAPITests(unittest.TestCase):
    def test_owner_read_and_gates(self):
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(conn.close)
        populate(conn)
        delivery(conn, "d", "2027-01-06", "scheduled", [line()])
        enabled, ready, calls = [False], [True], []

        @contextmanager
        def db():
            calls.append(1)
            yield Cursor(conn)

        @contextmanager
        def cursor(connection):
            yield connection

        with patch("app.subscription_admin_api.subscription_read_cursor", cursor), patch(
                "app.subscription_admin_api.subscription_schema_ready", lambda _: ready[0]):
            client = client_for(db, lambda: enabled[0])
            self.addCleanup(client.close)
            self.assertEqual(client.get(PATH).status_code, 401)
            self.assertEqual(client.get(PATH, headers=HEADERS).status_code, 503)
            self.assertEqual(calls, [])
            enabled[0] = True
            ready[0] = False
            self.assertEqual(client.get(PATH, headers=HEADERS).status_code, 503)
            ready[0] = True
            result = client.get(PATH, headers=HEADERS)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["preparation"][0]["quantity"], 2)
            self.assertNotIn("PRIVATE", result.text)
            self.assertEqual(client.post(PATH, headers=HEADERS).status_code, 405)
            self.assertEqual(client.get(PATH.replace("2027-01-06", "invalid"), headers=HEADERS).status_code, 422)


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class DailyOperationsNativeTests(unittest.TestCase):
    def test_native_queue_and_transition(self):
        import psycopg
        from psycopg import sql
        from app.database import PostgresConnection
        from app.subscription_delivery_operations import advance_delivery

        schema = "leafreef_qa_" + uuid.uuid4().hex
        with psycopg.connect(os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"]) as conn:
            self.assertEqual(conn.info.dbname, "leafreef_subscription_qa")
            self.assertEqual(conn.info.server_version // 10000, 17)

            @contextmanager
            def db():
                yield PostgresConnection(conn)

            with conn.transaction(force_rollback=True):
                conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
                populate(conn)
                delivery(conn, "a", "2027-01-05", "scheduled", [line()])
                delivery(conn, "b", "2027-01-06", "preparing", [line(quantity=3)])
                with client_for(db, lambda: True) as client:
                    initial = client.get(PATH, headers=HEADERS).json()
                    self.assertEqual(initial["preparation"][0]["quantity"], 5)
                    self.assertEqual(initial["overdue"], 1)
                    advance_delivery(conn, "c", "cy", "b", "preparing", "delivering", confirmed=True)
                    result = client.get(PATH, headers=HEADERS).json()
                    self.assertEqual(result["preparation"][0]["quantity"], 2)
                    self.assertEqual(result["counts"]["delivering"], 1)
                    self.assertNotIn("PRIVATE", str(result))
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)).fetchone())
