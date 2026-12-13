import json
import sqlite3
import unittest
from contextlib import contextmanager
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from app import subscriptions, config_documents
from app.subscription_schema import DDL
from app.subscription_enrollment import EnrollmentRequest, EnrollmentAcceptance, enrollment_quote, enroll_pending_contract
from app.subscription_enrollment_api import make_subscription_enrollment_router

SECRET = "synthetic-owner-secret"
PRODUCTS = [{"id": "abc", "name": "خضار", "unit": "g",
             "options_json": json.dumps({"package_mode": "explicit",
                 "variants": [{"id": "base", "name": "عبوة", "enabled": True,
                               "price_halalas": 200, "weight": 150}], "modifiers": []})}]
CITIES = [{"id": "abha", "enabled": 1, "district": "", "fee_halalas": 1000}]
TODAY = date(2027, 1, 1)


def save_offer(conn, price=5000):
    plan = {"id": "week", "name": "Weekly", "description": "Test plan",
            "cadence": "weekly", "deliveries": 2, "price_halalas": price,
            "delivery_included": False, "enabled": True,
            "contents": [{"product_id": "abc", "variant_id": "base", "quantity": 2}]}
    config_documents.write_items(conn, subscriptions.KEY, [subscriptions.Offers(enabled=True, plans=[plan]).model_dump()])
    return subscriptions.read(conn)["revision"]


def enrollment_fixture(conn):
    conn.execute("CREATE TABLE config (key TEXT PRIMARY KEY, value TEXT)")
    for statement in DDL:
        conn.execute(statement)
    return save_offer(conn)


def request_for(revision, **overrides):
    values = dict(request_id="request1", customer_name="Synthetic", customer_phone="0500000000",
                  plan_id="week", revision=revision, city_id="abha", anchor="2027-01-02")
    return EnrollmentRequest(**{**values, **overrides})


def acceptance_for(request, quote, **overrides):
    return EnrollmentAcceptance(**{**request.model_dump(), "accepted": True,
                                   "quote_token": quote["quote_token"], **overrides})


class PortableCursor:
    """SQLite query adapter; advisory locking exercised only in native PG."""
    def __init__(self, conn):
        self.conn = conn

    def execute(self, query, params=()):
        if "pg_advisory_xact_lock" in query:
            return self.conn.execute("SELECT 1")
        return self.conn.execute(query.replace("%s", "?"), params)


class SubscriptionEnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.row_factory = sqlite3.Row
        self.cursor = PortableCursor(self.conn)
        self.rev = enrollment_fixture(self.conn)
        self.request = request_for(self.rev)

    def quote(self, request=None, cities=CITIES):
        return enrollment_quote(self.conn, request or self.request, PRODUCTS, cities, SECRET, today=TODAY)

    def accept(self, request, cities=CITIES):
        return enroll_pending_contract(self.conn, self.cursor, request, PRODUCTS, cities, SECRET, today=TODAY)

    def count(self, table):
        return self.conn.execute("SELECT COUNT(*) FROM subscription_" + table).fetchone()[0]

    def test_quote_and_pending_replay(self):
        quote = self.quote()
        self.assertEqual(quote["total_halalas"], 7000)
        self.assertEqual(len(quote["delivery_menus"]), 2)
        self.assertEqual(self.count("customers"), 0)
        accepted = acceptance_for(self.request, quote)
        cid = self.accept(accepted)
        self.assertEqual(self.conn.execute("SELECT status FROM subscription_contracts").fetchone()[0], "pending")
        self.assertEqual(self.count("events"), 2)
        save_offer(self.conn, 6000)
        self.assertEqual(self.accept(accepted), cid)
        self.assertEqual((self.count("contracts"), self.count("customers"), self.count("events"), self.count("payments"), self.count("cycles")), (1,1,2,0,0))

    def test_changed_quote_refused_before_customer_write(self):
        accepted = acceptance_for(self.request, self.quote())
        with self.assertRaises(ValueError):
            self.accept(accepted, [{**CITIES[0], "fee_halalas": 1100}])
        with self.assertRaises(ValueError):
            self.accept(acceptance_for(self.request, self.quote(), customer_name="Other"))
        self.assertEqual(self.count("customers"), 0)

    def test_request_conflict_and_customer_reuse(self):
        first = acceptance_for(self.request, self.quote())
        self.accept(first)
        other = request_for(self.rev, request_id="request2", customer_phone="+966500000000")
        self.accept(acceptance_for(other, self.quote(other)))
        self.assertEqual((self.count("customers"), self.count("contracts")), (1,2))
        conflict = request_for(self.rev, customer_name="Different")
        with self.assertRaises(ValueError):
            self.accept(acceptance_for(conflict, self.quote(conflict)))
        different = request_for(self.rev, request_id="request3", customer_name="Different")
        with self.assertRaises(ValueError):
            self.accept(acceptance_for(different, self.quote(different)))
        self.assertEqual(self.count("contracts"), 2)

    def test_validation_and_past(self):
        for overrides in ({"customer_phone":"123"}, {"accepted":1}, {"price_halalas":1}):
            with self.assertRaises(ValueError):
                acceptance_for(self.request, self.quote(), **overrides)
        with self.assertRaises(ValueError):
            self.quote(request_for(self.rev, anchor="2026-12-31"))

    def test_owner_api_gate_and_auth(self):
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        rev = enrollment_fixture(conn)
        calls = []
        @contextmanager
        def db():
            calls.append(1)
            with conn:
                yield conn
        @contextmanager
        def cursor(c):
            yield PortableCursor(c)
        def auth(authorization: str | None = Header(None)):
            if authorization != "owner":
                raise HTTPException(401)
        enabled = [False]
        app = FastAPI()
        app.include_router(make_subscription_enrollment_router(db, auth, lambda: enabled[0],
                           lambda: SECRET, lambda c: PRODUCTS, lambda c: CITIES))
        client = TestClient(app)
        base = "/api/admin/subscription-enrollment"
        headers = {"Authorization":"owner"}
        anchor = (datetime.now(ZoneInfo("Asia/Riyadh")).date() + timedelta(days=1)).isoformat()
        request = request_for(rev, anchor=anchor).model_dump(mode="json")
        self.assertEqual(client.post(base+"/quote", json=request).status_code,401)
        self.assertEqual(client.post(base+"/quote", json=request, headers=headers).status_code,503)
        self.assertEqual(calls,[])
        enabled[0]=True
        with patch("app.subscription_enrollment_api.subscription_read_cursor", cursor), patch("app.subscription_enrollment_api.subscription_enrollment_ready", return_value=True):
            quote=client.post(base+"/quote",json=request,headers=headers)
            self.assertEqual(quote.status_code,200)
            accepted={**request,"accepted":True,"quote_token":quote.json()["quote_token"]}
            response=client.post(base+"/accept",json=accepted,headers=headers)
            self.assertEqual(response.status_code,200)
            self.assertEqual(client.post(base+"/accept",json=accepted,headers=headers).json(),response.json())
            self.assertEqual(client.post(base+"/accept",json={**accepted,"accepted":False},headers=headers).status_code,422)


    def test_monthly_enrollment_activation_collection_delivery_and_renewal(self):
        from app.subscription_activation import activate_first_cycle
        from app.subscription_collection import record_collection
        from app.subscription_delivery_operations import advance_delivery
        from app.subscription_renewal import renewal_preview, renew_cycle

        offer = subscriptions.read(self.conn)['offers']
        offer['plans'][0].update(cadence='monthly', deliveries=2)
        config_documents.write_items(self.conn, subscriptions.KEY, [subscriptions.Offers.model_validate(offer).model_dump()])
        revision = subscriptions.read(self.conn)['revision']
        request = request_for(revision, anchor='2027-01-31')
        quote = self.quote(request)
        self.assertEqual(quote['total_halalas'], 7000)
        contract = self.accept(acceptance_for(request, quote))
        address = {'city_id':'abha','address':'Synthetic destination'}
        dates = [date(2027,1,31), date(2027,2,27)]
        # Portable sequential SQL test; advisory locks remain native-PG-only.
        cycle = activate_first_cycle(self.cursor, contract, dates, address, confirmed=True, today=TODAY)
        self.assertEqual(activate_first_cycle(self.cursor, contract, dates, address, confirmed=True, today=TODAY), cycle)
        payment = record_collection(self.cursor, cycle, 'receipt1', 7000, receipt_verified=True)
        self.assertEqual(record_collection(self.cursor, cycle, 'receipt1', 7000, receipt_verified=True), payment)
        with self.assertRaises(ValueError):
            record_collection(self.cursor, cycle, 'receipt2', 1, receipt_verified=True)
        delivery = self.conn.execute('SELECT id FROM subscription_deliveries WHERE cycle_id=? ORDER BY delivery_date',(cycle,)).fetchone()[0]
        for old,new in [('scheduled','preparing'),('preparing','delivering'),('delivering','delivered')]:
            self.assertEqual(advance_delivery(self.cursor,contract,cycle,delivery,old,new,confirmed=True),new)
            self.assertEqual(advance_delivery(self.cursor,contract,cycle,delivery,old,new,confirmed=True),new)
        preview = renewal_preview(self.cursor, contract, today=TODAY)
        self.assertEqual((preview['start_date'],preview['end_date'],preview['due_halalas']),('2027-02-28','2027-03-31',7000))
        next_dates = [date(2027,2,28),date(2027,3,30)]
        renewed = renew_cycle(self.cursor,contract,1,next_dates,address,confirmed=True,today=TODAY)
        self.assertNotEqual(renewed,cycle)
        self.assertEqual(renew_cycle(self.cursor,contract,1,next_dates,address,confirmed=True,today=TODAY),renewed)
        self.assertEqual((self.count('contracts'),self.count('cycles'),self.count('deliveries'),self.count('payments')),(1,2,4,1))
