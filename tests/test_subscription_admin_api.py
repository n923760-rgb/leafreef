"""Admin API boundary tests without a running store."""
from contextlib import contextmanager
import sqlite3
import unittest
from unittest.mock import patch
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from app.subscription_admin_api import make_subscription_admin_router
from test_subscription_admin_read import SQLiteAdapter, seed

BASE = "/api/admin/subscription-contracts"


def owner_auth_fixture(authorization: str | None = Header(None)):
    if authorization != "test-owner":
        raise HTTPException(401)


class SubscriptionAdminAPITests(unittest.TestCase):
    def setUp(self):
        self.sql = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.sql.close)
        self.conn = SQLiteAdapter(self.sql)
        seed(self.conn)
        self.enabled = True
        self.ready = True
        self.calls = 0

        @contextmanager
        def db():
            self.calls += 1
            yield self.conn

        @contextmanager
        def read_cursor(connection):
            yield connection

        cursor_patch = patch("app.subscription_admin_api.subscription_read_cursor", read_cursor)
        ready_patch = patch("app.subscription_admin_api.subscription_schema_ready", lambda _: self.ready)
        for patcher in (cursor_patch, ready_patch):
            patcher.start()
            self.addCleanup(patcher.stop)
        app = FastAPI()
        app.include_router(make_subscription_admin_router(db, owner_auth_fixture, lambda: self.enabled))
        self.client = TestClient(app)
        self.headers = {"Authorization": "test-owner"}

    def get(self, suffix=""):
        return self.client.get(BASE + suffix, headers=self.headers)

    def test_auth_before_reads(self):
        for suffix in ("", "?attention=balance", "/availability", "/a/cycles", "/a/cycles/x/deliveries"):
            self.assertEqual(self.client.get(BASE + suffix).status_code, 401)
        self.assertEqual(self.calls, 0)

    def test_disabled_no_db(self):
        self.enabled = False
        self.assertEqual(self.get("/availability").json(), {"ready": False})
        self.assertEqual(self.get().status_code, 503)
        self.assertEqual(self.calls, 0)

    def test_incomplete_schema_not_empty_success(self):
        self.ready = False
        self.assertEqual(self.get("/availability").json(), {"ready": False})
        self.assertEqual(self.get().status_code, 503)

    def test_contract_projection_and_scoped_deliveries(self):
        self.assertEqual(self.get("/availability").json(), {"ready": True})
        result = self.get("?status=active")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["items"][0]["remaining_halalas"], 2000)
        self.assertEqual(result.json()["items"][0]["latest_cycle_end"], "2027-01-15")
        self.assertIsInstance(result.json()["items"][0]["renewal_days"], int)
        self.assertNotIn("secret-phone", result.text)
        self.assertEqual(self.get("/a/cycles?limit=1").json()["next_after"], 0)
        response = self.get("/a/cycles/x/deliveries")
        self.assertEqual(len(response.json()), 2)
        self.assertNotIn("secret-address", response.text)
        self.assertEqual(self.get("/b/cycles/x/deliveries").json(), [])

    def test_read_only_ledger_scope_and_paging(self):
        self.assertEqual(self.client.get(BASE+"/a/payments").status_code,401)
        self.assertEqual(self.calls,0)
        self.sql.commit()
        self.sql.execute("PRAGMA query_only=ON")
        first = self.get("/a/payments?limit=1")
        self.assertEqual(first.status_code,200)
        self.assertEqual([p["id"] for p in first.json()["items"]],["p3"])
        self.assertEqual(first.json()["next_after"],"p3")
        self.assertNotIn("request_id",first.text)
        self.assertNotIn("secret-",first.text)
        self.assertEqual([p["id"] for p in self.get("/a/payments?after=p3").json()["items"]],["p2","p1"])
        self.assertEqual([p["id"] for p in self.get("/a/payments?cycle_id=x").json()["items"]],["p2","p1"])
        for suffix in ("?cycle_id=z","?after=p4","?cycle_id=x&after=p3"):
            self.assertEqual(self.get("/a/payments"+suffix).json(),{"items":[],"next_after":None})
        self.enabled=False
        self.assertEqual(self.get("/a/payments").status_code,503)

    def test_cycle_payment_state_filter(self):
        self.assertEqual(self.client.get(BASE+"/a/cycles?payment_state=paid").status_code,401)
        self.assertEqual(self.calls,0)
        self.sql.commit()
        self.sql.execute("PRAGMA query_only=ON")
        for state, expected in (("outstanding",[0]),("unpaid",[]),("partial",[0]),("paid",[1])):
            result = self.get("/a/cycles?limit=1&payment_state="+state)
            self.assertEqual(result.status_code,200)
            self.assertEqual([c["index"] for c in result.json()["items"]],expected)
            self.assertIsNone(result.json()["next_after"])
        self.assertEqual(self.get("/a/cycles?payment_state=outstanding&after=0").json()["items"],[])
        self.assertEqual(self.get("/a/cycles?payment_state=other").status_code,422)

    def test_attention_filter(self):
        result = self.get("?attention=balance&limit=1")
        self.assertEqual(result.status_code, 200)
        self.assertEqual([x["id"] for x in result.json()["items"]], ["a"])
        self.assertEqual(result.json()["next_after"], "a")
        self.assertEqual([x["id"] for x in self.get("?attention=balance&after=a").json()["items"]], ["c"])
        self.assertEqual(self.get("?attention=balance&status=pending").json()["items"], [])

    def test_search_owner_read_only_and_pagination(self):
        url = BASE + "/search"
        self.assertEqual(self.client.post(url,json={"search":"Synthetic"}).status_code,401)
        self.assertEqual(self.calls,0)
        self.sql.commit()
        self.sql.execute("PRAGMA query_only=ON")
        result = self.client.post(url+"?attention=balance&limit=1",headers=self.headers,json={"search":"synthetic"})
        self.assertEqual(result.status_code,200)
        self.assertEqual([x["id"] for x in result.json()["items"]],["a"])
        self.assertEqual(result.json()["next_after"],"a")
        self.assertNotIn("secret-phone",result.text)
        second = self.client.post(url+"?attention=balance&after=a",headers=self.headers,json={"search":"synthetic"})
        self.assertEqual([x["id"] for x in second.json()["items"]],["c"])
        self.enabled = False
        self.assertEqual(self.client.post(url,headers=self.headers,json={"search":"synthetic"}).status_code,503)

    def test_search_invalid_body_never_echoed_or_read(self):
        for payload in ({"search":" "},{"search":"secret-marker"*100},{"search":["secret-marker"]},
                        {"search":"secret-marker","extra":1},{"search":"a\x00"}):
            response = self.client.post(BASE+"/search",headers=self.headers,json=payload)
            self.assertEqual(response.status_code,422)
            self.assertNotIn("secret-marker",response.text)
        for raw in ("{secret-marker","x"*4097, "["*2000+"]"*2000):
            response = self.client.post(BASE+"/search",headers=self.headers,content=raw)
            self.assertEqual(response.status_code,422)
            self.assertNotIn("secret-marker", response.text)
        self.assertEqual(self.calls,0)

    def test_invalid_and_mutation(self):
        for suffix in ("?limit=101", "?status=other", "?attention=other", "/a/cycles?after=-1", "/a/cycles?after=99999999999", "/a/payments?limit=101", "/a/payments?after=bad%2Fid"):
            self.assertEqual(self.get(suffix).status_code, 422)
        self.assertEqual(self.client.post(BASE, headers=self.headers).status_code, 405)
        self.assertEqual(self.calls, 0)

    def test_invalid_data_sanitized(self):
        self.conn.execute("UPDATE subscription_contracts SET terms_json='{}' WHERE id='a'")
        response = self.get()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "إدارة الاشتراكات غير جاهزة حاليًا"})
