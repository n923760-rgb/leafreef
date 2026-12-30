"""Scoped owner delivery endpoint: portable and opt-in PostgreSQL acceptance."""
from contextlib import contextmanager
import os
import sqlite3
import unittest
from unittest.mock import patch
import uuid

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

from app.subscription_delivery_api import make_subscription_delivery_router
from test_subscription_daily_operations import populate, delivery, line

BASE = "/api/admin/subscription-deliveries"
PATH = BASE + "/c/cy/d"
HEADERS = {"Authorization": "owner"}
START = {"expected": "scheduled", "target": "preparing", "confirmed": True}


def owner_auth(authorization: str | None = Header(None)):
    if authorization != "owner":
        raise HTTPException(401)


def fixture(conn):
    populate(conn)
    delivery(conn, "d", "2027-01-06", "scheduled", [line()])
    conn.execute("UPDATE subscription_customers SET name='Synthetic customer',phone='0500000000'")
    conn.execute("""UPDATE subscription_deliveries
                    SET address_json='{"city_id":"abha","address":"Synthetic destination"}'""")


def client_for(db, enabled):
    app = FastAPI()
    app.include_router(make_subscription_delivery_router(db, owner_auth, enabled))
    return TestClient(app)


class PortableCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, query, params=()):
        if "pg_advisory_xact_lock" in query:
            return self.conn.execute("SELECT 1")
        return self.conn.execute(query.replace("%s", "?"), params)


class DeliveryAPITests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.conn.close)
        fixture(self.conn)
        self.conn.commit()
        self.enabled, self.ready, self.calls = True, True, 0

        @contextmanager
        def db():
            self.calls += 1
            with self.conn:
                yield PortableCursor(self.conn)

        @contextmanager
        def cursor(connection):
            yield connection

        for patcher in (
            patch("app.subscription_delivery_api.subscription_read_cursor", cursor),
            patch("app.subscription_delivery_api.delivery_operations_ready", lambda _: self.ready),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = client_for(db, lambda: self.enabled)
        self.addCleanup(self.client.close)

    def post(self, payload=START, path=PATH):
        return self.client.post(path, json=payload, headers=HEADERS)

    def test_auth_gates_and_readiness(self):
        self.assertEqual(self.client.get(PATH).status_code, 401)
        self.assertEqual(self.client.post(PATH, json=START).status_code, 401)
        self.enabled = False
        self.assertEqual(self.client.get(BASE+"/availability", headers=HEADERS).json(), {"ready":False})
        self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.calls, 0)
        self.enabled, self.ready = True, False
        self.assertEqual(self.post().status_code, 503)

    def test_scoped_private_detail_and_no_cache(self):
        r = self.client.get(PATH, headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["cache-control"], "no-store")
        self.assertEqual(r.json()["address"], "Synthetic destination")
        self.assertEqual(r.json()["next_status"], "preparing")
        self.assertEqual(set(r.json()), {"id","contract_id","cycle_id","date","status",
                         "customer_name","customer_phone","city_id","address","next_status"})
        for path in (BASE+"/wrong/cy/d",BASE+"/c/wrong/d",BASE+"/c/cy/wrong"):
            other = self.client.get(path, headers=HEADERS)
            self.assertEqual(other.status_code, 409)
            self.assertNotIn("Synthetic", other.text)
            self.assertEqual(self.post(path=path).status_code, 409)

    def test_confirmation_extra_fields_and_invalid_transitions(self):
        for body in ({**START,"confirmed":1},{**START,"confirmed":False},
                     {**START,"amount_halalas":100}, {**START,"target":"canceled"}):
            with self.subTest(body=body):
                self.assertEqual(self.post(body).status_code, 422)
        self.assertEqual(self.calls, 0)
        self.assertEqual(self.post({**START,"target":"delivered"}).status_code,409)
        self.assertEqual(self.conn.execute("SELECT status FROM subscription_deliveries").fetchone(),("scheduled",))

    def test_replay_progress_and_financial_history(self):
        # Payment gate: preparation is refused until the cycle is paid.
        self.assertEqual(self.post().status_code, 409)
        with self.conn:
            self.conn.execute(
                "INSERT INTO subscription_payments VALUES ('p1','cy','pay1',5000,'now')")
        cycle = self.conn.execute("SELECT * FROM subscription_cycles").fetchall()
        snapshots = self.conn.execute("SELECT contents_json,address_json FROM subscription_deliveries").fetchall()
        for _ in range(2):
            self.assertEqual(self.post().json(),{"id":"d","status":"preparing"})
        self.assertEqual(self.post({"expected":"preparing","target":"delivering","confirmed":True}).status_code,200)
        self.assertEqual(self.post().status_code,409)
        self.assertEqual(self.post({"expected":"delivering","target":"delivered","confirmed":True}).status_code,200)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subscription_events").fetchone(),(3,))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subscription_payments").fetchone(),(1,))
        self.assertEqual(self.conn.execute("SELECT * FROM subscription_cycles").fetchall(),cycle)
        self.assertEqual(self.conn.execute("SELECT contents_json,address_json FROM subscription_deliveries").fetchall(),snapshots)

    def test_malformed_snapshot_or_inactive_contract_refused(self):
        with self.conn:
            self.conn.execute("UPDATE subscription_contracts SET status='paused'")
        self.assertIsNone(self.client.get(PATH,headers=HEADERS).json()["next_status"])
        self.assertEqual(self.post().status_code,409)
        with self.conn:
            self.conn.execute("UPDATE subscription_contracts SET status='active'")
            self.conn.execute("UPDATE subscription_deliveries SET contents_json='[]'")
        self.assertEqual(self.post().status_code,409)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM subscription_events").fetchone(),(0,))


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class DeliveryAPINativeTests(unittest.TestCase):
    def test_native_delivery_api_and_rollback(self):
        import psycopg
        from psycopg import sql
        from app.database import PostgresConnection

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
                with client_for(db, lambda: True) as client:
                    self.assertEqual(client.get(BASE+"/availability",headers=HEADERS).json(),{"ready":False})
                    fixture(conn)
                    self.assertEqual(client.get(BASE+"/availability",headers=HEADERS).json(),{"ready":True})
                    self.assertEqual(client.get(PATH,headers=HEADERS).json()["next_status"],"preparing")
                    for _ in range(2):
                        self.assertEqual(client.post(PATH,json=START,headers=HEADERS).json(),
                                         {"id":"d","status":"preparing"})
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM subscription_events").fetchone(),(1,))
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM subscription_payments").fetchone(),(0,))
            self.assertIsNone(conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s",(schema,)).fetchone())
