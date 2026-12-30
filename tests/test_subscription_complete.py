import json
import sqlite3
import unittest
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

from app import config_documents, delivery, subscriptions
from app.subscription_collection import record_collection
from app.subscription_complete import (
    activate_paid_contract, cancel_contract, contract_for_token, customer_view,
    pause_contract, release_delivery, reserve_delivery, resume_contract,
    revoke_token, rotate_token, skip_delivery,
)
from app.subscription_delivery_operations import advance_delivery
from app.subscription_policy import Policy, read as read_policy, update as update_policy
from app.subscription_purchase import (
    PurchaseAcceptance, PurchaseRequest, accept_purchase, purchase_quote,
)
from app.subscription_purchase_api import make_subscription_purchase_router
from app.subscription_renewal import renew_cycle
from app.subscription_schema import DDL

SECRET = "test-secret-for-subscription-complete"
TODAY = date(2027, 1, 4)  # Monday
ANCHOR = date(2027, 1, 11)  # Monday
NOW = datetime(2027, 1, 9, 9, tzinfo=timezone.utc)
CITIES = [{"id": "abha", "city": "أبها", "district": "", "enabled": 1, "fee_halalas": 1000}]


class PortableCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, query, params=()):
        if "pg_advisory_xact_lock" in query:
            return self.conn.execute("SELECT 1")
        return self.conn.execute(query.replace("%s", "?"), params)


def make_conn(stock=10, skip_policy="credit", credit_limit=0, window_capacity=2):
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE config (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute(
        "CREATE TABLE products (id TEXT PRIMARY KEY, name TEXT, unit TEXT, weight INTEGER,"
        " price_halalas INTEGER, price_approved INTEGER, enabled INTEGER, archived INTEGER,"
        " options_json TEXT)")
    options = {"package_mode": "explicit", "stock": None,
               "variants": [{"id": "base", "name": "عبوة", "weight": 150,
                             "price_halalas": 200, "enabled": True, "stock": stock}],
               "modifiers": []}
    conn.execute("INSERT INTO products VALUES ('abc','خضار','g',150,200,1,1,0,?)",
                 (json.dumps(options),))
    conn.execute(
        "CREATE TABLE zones (id TEXT PRIMARY KEY, city TEXT, district TEXT,"
        " fee_halalas INTEGER, enabled INTEGER)")
    conn.execute("INSERT INTO zones VALUES ('abha','أبها','',1000,1)")
    conn.execute(
        "CREATE TABLE orders (id TEXT PRIMARY KEY, delivery_date TEXT,"
        " delivery_window_start TEXT, delivery_window_end TEXT, delivery_city TEXT,"
        " fulfilment_status TEXT, payment_status TEXT)")
    conn.execute(
        "CREATE TABLE stock_reservations (order_id TEXT, product_id TEXT, variant_id TEXT,"
        " quantity INTEGER, state TEXT DEFAULT 'held',"
        " PRIMARY KEY(order_id,product_id,variant_id))")
    for statement in DDL:
        conn.execute(statement)
    plans = [
        {"id": "week", "name": "Weekly", "description": "Test", "cadence": "weekly",
         "deliveries": 2, "price_halalas": 5000, "delivery_included": False,
         "enabled": True, "purchase_type": "recurring",
         "contents": [{"product_id": "abc", "variant_id": "base", "quantity": 2}]},
        {"id": "month", "name": "Monthly", "description": "Test", "cadence": "monthly",
         "deliveries": 4, "price_halalas": 18000, "delivery_included": True,
         "enabled": True, "purchase_type": "recurring",
         "contents": [{"product_id": "abc", "variant_id": "base", "quantity": 1}]},
    ]
    config_documents.write_items(
        conn, subscriptions.KEY,
        [subscriptions.Offers(enabled=True, plans=plans).model_dump()])
    revision = subscriptions.read(conn)["revision"]
    policy = Policy(terms_text="شروط الاشتراك المعتمدة من المالك",
                    skip_policy=skip_policy, credit_limit_halalas=credit_limit)
    update_policy(conn, read_policy(conn)["revision"], policy)
    settings = {"أبها": {"enabled": True, "weekdays": [0, 1, 2, 3, 4, 5, 6],
                         "windows": [{"start": "09:00", "end": "12:00",
                                      "capacity": window_capacity}],
                         "daily_capacity": window_capacity, "cutoff_time": "20:00"}}
    config_documents.write_items(conn, delivery.KEY, settings)
    cfg = {r["key"]: r["value"] for r in conn.execute("SELECT key,value FROM config")}
    products = [dict(r) for r in conn.execute("SELECT * FROM products")]
    return conn, revision, cfg, products


def purchase_request(revision, plan="week", **overrides):
    dates = [ANCHOR, ANCHOR + timedelta(days=2)] if plan == "week" else \
        [ANCHOR + timedelta(days=7 * i) for i in range(4)]
    values = dict(request_id="req1", customer_name="Synthetic",
                  customer_phone="0500000000", plan_id=plan, revision=revision,
                  city_id="abha", anchor=ANCHOR, address="حي النزهة شارع الملك فهد",
                  window_start="09:00", window_end="12:00",
                  delivery_dates=dates, method="bank")
    values.update(overrides)
    return PurchaseRequest(**values)


class PurchaseBase(unittest.TestCase):
    def setUp(self):
        self.conn, self.rev, self.cfg, self.products = make_conn()
        self.addCleanup(self.conn.close)
        self.cursor = PortableCursor(self.conn)

    def quote(self, request):
        return purchase_quote(self.conn, request, self.products, CITIES,
                              self.cfg, SECRET, today=TODAY, now=NOW)

    def accept(self, request, quote):
        accepted = PurchaseAcceptance(
            **request.model_dump(), accepted=True,
            quote_token=quote["quote_token"], quote_expires=quote["quote_expires"])
        return accept_purchase(self.conn, self.cursor, accepted, self.products,
                               CITIES, self.cfg, SECRET, today=TODAY, now=NOW)

    def buy(self, plan="week", **overrides):
        request = purchase_request(self.rev, plan, **overrides)
        return self.accept(request, self.quote(request))

    def pay_and_activate(self, result, amount=None):
        record_collection(self.cursor, result["cycle_id"], "pay-" + result["contract_id"][:8],
                          amount or result["total_halalas"], receipt_verified=True)
        return activate_paid_contract(self.conn, self.cursor,
                                      result["contract_id"], cfg=self.cfg, now=NOW)

    def stock(self):
        raw = self.conn.execute(
            "SELECT options_json FROM products WHERE id='abc'").fetchone()[0]
        return json.loads(raw)["variants"][0]["stock"]

class PurchaseTests(PurchaseBase):
    def test_weekly_purchase_pending_then_activation_after_payment(self):
        result = self.buy()
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["total_halalas"], 7000)  # 5000 + 2*1000 fee
        self.assertEqual(self.stock(), 10)  # no stock held before payment
        with self.assertRaises(ValueError):  # payment gate
            activate_paid_contract(self.conn, self.cursor,
                                   result["contract_id"], cfg=self.cfg, now=NOW)
        self.pay_and_activate(result)
        status = self.conn.execute("SELECT status FROM subscription_contracts").fetchone()[0]
        self.assertEqual(status, "active")
        self.assertEqual(self.stock(), 6)  # 2 deliveries x 2 units reserved
        holds = self.conn.execute(
            "SELECT COALESCE(SUM(quantity),0) FROM subscription_stock_holds "
            "WHERE state='held'").fetchone()[0]
        self.assertEqual(holds, 4)

    def test_monthly_purchase_and_idempotent_replay(self):
        request = purchase_request(self.rev, "month")
        quote = self.quote(request)
        self.assertEqual(quote["total_halalas"], 18000)  # delivery included
        first = self.accept(request, quote)
        replay = self.accept(request, quote)
        self.assertEqual(replay["contract_id"], first["contract_id"])
        self.assertEqual(replay["customer_token"], first["customer_token"])
        self.assertTrue(replay["replayed"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM subscription_contracts").fetchone()[0], 1)
        conflict = purchase_request(self.rev, "month", customer_name="Other")
        with self.assertRaises(ValueError):
            self.accept(conflict, self.quote(conflict))

    def test_price_change_and_expired_quote_refused(self):
        request = purchase_request(self.rev)
        quote = self.quote(request)
        # Owner raises the price after the quote.
        doc = subscriptions.read(self.conn)
        offers = doc["offers"]
        offers["plans"][0]["price_halalas"] = 6000
        config_documents.write_items(self.conn, subscriptions.KEY, [offers])
        with self.assertRaises(ValueError):
            self.accept(request, quote)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM subscription_contracts").fetchone()[0], 0)

    def test_capacity_counts_subscription_deliveries(self):
        self.buy()
        day_booked, window_booked = delivery.booked_counts(
            self.conn, "أبها", ANCHOR, ANCHOR, include_subscriptions=True)
        self.assertEqual(day_booked[ANCHOR.isoformat()], 1)
        self.assertEqual(window_booked[(ANCHOR.isoformat(), "09:00", "12:00")], 1)
        # Window capacity is 2: one more fits, the third is refused.
        self.buy(request_id="req2", customer_phone="0500000001")
        third = purchase_request(self.rev, request_id="req3",
                                 customer_phone="0500000002")
        with self.assertRaises(ValueError):
            self.quote(third)

    def test_token_view_isolation_rotate_revoke(self):
        first = self.buy()
        second = self.buy(request_id="req2", customer_phone="0500000001")
        self.assertEqual(contract_for_token(self.cursor, first["customer_token"]),
                         first["contract_id"])
        view = customer_view(self.cursor, first["contract_id"])
        self.assertEqual(view["contract_id"], first["contract_id"])
        self.assertNotIn("phone", json.dumps(view))
        rotated = rotate_token(self.cursor, first["contract_id"])
        self.assertIsNone(contract_for_token(self.cursor, first["customer_token"]))
        self.assertEqual(contract_for_token(self.cursor, rotated), first["contract_id"])
        revoke_token(self.cursor, first["contract_id"])
        self.assertIsNone(contract_for_token(self.cursor, rotated))
        self.assertEqual(contract_for_token(self.cursor, second["customer_token"]),
                         second["contract_id"])
        stored = self.conn.execute(
            "SELECT token_hash FROM subscription_customer_tokens WHERE contract_id=?",
            (second["contract_id"],)).fetchone()[0]
        self.assertNotEqual(stored, second["customer_token"])


class LifecycleTests(PurchaseBase):
    def active(self, **kwargs):
        result = self.buy(**kwargs)
        self.pay_and_activate(result)
        return result

    def deliveries(self, contract_id):
        return self.conn.execute(
            "SELECT d.id,d.delivery_date,d.status FROM subscription_deliveries d "
            "JOIN subscription_cycles cy ON cy.id=d.cycle_id WHERE cy.contract_id=? "
            "ORDER BY d.delivery_date", (contract_id,)).fetchall()

    def test_skip_credit_releases_stock_and_records_event(self):
        result = self.active()
        delivery_id = self.deliveries(result["contract_id"])[0][0]
        policy = read_policy(self.conn)["policy"]
        outcome = skip_delivery(self.conn, self.cursor, result["contract_id"],
                                delivery_id, policy=policy, cfg=self.cfg, now=NOW)
        self.assertEqual(outcome["status"], "skipped")
        self.assertEqual(outcome["credit_halalas"], 3500)  # 7000/2 allocated
        self.assertEqual(self.stock(), 8)  # one delivery released
        view = customer_view(self.cursor, result["contract_id"])
        self.assertEqual(view["credit_halalas"], 3500)
        events = [r[0] for r in self.conn.execute(
            "SELECT event_type FROM subscription_events")]
        self.assertTrue(any(e.startswith("delivery_skipped:") for e in events))
        with self.assertRaises(ValueError):  # already skipped
            skip_delivery(self.conn, self.cursor, result["contract_id"],
                          delivery_id, policy=policy, cfg=self.cfg, now=NOW)

    def test_skip_after_cutoff_refused(self):
        result = self.active()
        delivery_id = self.deliveries(result["contract_id"])[0][0]
        late = datetime(2027, 1, 10, 18, tzinfo=timezone.utc)  # 21:00 Riyadh, day before
        with self.assertRaises(ValueError):
            skip_delivery(self.conn, self.cursor, result["contract_id"], delivery_id,
                          policy=read_policy(self.conn)["policy"], cfg=self.cfg, now=late)

    def test_pause_postpone_and_resume_shifts_schedule(self):
        result = self.active()
        before = [d[1] for d in self.deliveries(result["contract_id"])]
        pause_contract(self.conn, self.cursor, result["contract_id"],
                       mode="postpone", now=datetime(2027, 1, 9, tzinfo=timezone.utc))
        outcome = resume_contract(
            self.conn, self.cursor, result["contract_id"], cfg=self.cfg,
            now=datetime(2027, 1, 16, tzinfo=timezone.utc))  # 7 days later
        self.assertEqual(outcome["shift_days"], 7)
        after = [d[1] for d in self.deliveries(result["contract_id"])]
        self.assertEqual(after, [(date.fromisoformat(d) + timedelta(days=7)).isoformat()
                                 for d in before])
        # Renewal follows the shifted anchor without overlap.
        preview_dates = [ANCHOR + timedelta(days=14), ANCHOR + timedelta(days=16)]
        cycle_id = renew_cycle(
            self.cursor, result["contract_id"], 1, preview_dates,
            {"city_id": "abha", "address": "حي النزهة شارع الملك فهد"},
            confirmed=True, today=date(2027, 1, 16), require_payment=True)
        self.assertTrue(cycle_id)

    def test_pause_cancel_open_credits_and_cancel_effective(self):
        result = self.active()
        outcome = pause_contract(self.conn, self.cursor, result["contract_id"],
                                 mode="cancel_open", now=NOW)
        self.assertEqual(outcome["credit_halalas"], 7000)
        self.assertEqual(self.stock(), 10)
        resume_contract(self.conn, self.cursor, result["contract_id"],
                        cfg=self.cfg, now=NOW)
        canceled = cancel_contract(self.conn, self.cursor, result["contract_id"],
                                   actor="customer", now=NOW)
        # Paid cycle ends 2027-01-18; cancellation is effective then.
        self.assertEqual(canceled["effective_date"], "2027-01-18")
        self.assertEqual(canceled["status"], "active")

    def test_admin_cancel_immediate_documents_unused_credit(self):
        result = self.active()
        outcome = cancel_contract(self.conn, self.cursor, result["contract_id"],
                                  actor="admin", immediate=True, now=NOW)
        self.assertEqual(outcome["status"], "canceled")
        self.assertEqual(outcome["credit_halalas"], 7000)
        self.assertEqual(self.stock(), 10)
        events = [r[0] for r in self.conn.execute(
            "SELECT event_type FROM subscription_events")]
        self.assertTrue(any(e.startswith("canceled:credit:7000") for e in events))

    def test_preparing_and_renewal_payment_gates_with_override(self):
        result = self.buy()
        # Activate by override through the core gate path.
        from app.subscription_activation import activate_first_cycle
        dates = [ANCHOR, ANCHOR + timedelta(days=2)]
        activate_first_cycle(
            self.cursor, result["contract_id"], dates,
            {"city_id": "abha", "address": "حي النزهة شارع الملك فهد"},
            confirmed=True, today=TODAY, require_payment=True, payment_override=True)
        delivery_id = self.deliveries(result["contract_id"])[0][0]
        cycle_id = result["cycle_id"]
        with self.assertRaises(ValueError):
            advance_delivery(self.cursor, result["contract_id"], cycle_id, delivery_id,
                             "scheduled", "preparing", confirmed=True,
                             require_payment=True)
        advance_delivery(self.cursor, result["contract_id"], cycle_id, delivery_id,
                         "scheduled", "preparing", confirmed=True,
                         require_payment=True, payment_override=True)
        events = [r[0] for r in self.conn.execute(
            "SELECT event_type FROM subscription_events")]
        self.assertTrue(any(e.startswith("payment_override:preparing:") for e in events))
        with self.assertRaises(ValueError):  # renewal before paying cycle 0
            renew_cycle(self.cursor, result["contract_id"], 1,
                        [ANCHOR + timedelta(days=7), ANCHOR + timedelta(days=9)],
                        {"city_id": "abha", "address": "حي النزهة شارع الملك فهد"},
                        confirmed=True, today=TODAY, require_payment=True)


class ExtendPolicyTests(unittest.TestCase):
    def test_skip_extend_appends_replacement(self):
        conn, rev, cfg, products = make_conn(skip_policy="extend")
        self.addCleanup(conn.close)
        cursor = PortableCursor(conn)
        request = purchase_request(rev)
        quote = purchase_quote(conn, request, products, CITIES, cfg, SECRET,
                               today=TODAY, now=NOW)
        accepted = PurchaseAcceptance(**request.model_dump(), accepted=True,
                                      quote_token=quote["quote_token"],
                                      quote_expires=quote["quote_expires"])
        result = accept_purchase(conn, cursor, accepted, products, CITIES, cfg,
                                 SECRET, today=TODAY, now=NOW)
        record_collection(cursor, result["cycle_id"], "pay1",
                          result["total_halalas"], receipt_verified=True)
        activate_paid_contract(conn, cursor, result["contract_id"], cfg=cfg, now=NOW)
        delivery_id = conn.execute(
            "SELECT id FROM subscription_deliveries ORDER BY delivery_date").fetchone()[0]
        outcome = skip_delivery(conn, cursor, result["contract_id"], delivery_id,
                                policy=read_policy(conn)["policy"], cfg=cfg, now=NOW)
        self.assertEqual(outcome["policy"], "extend")
        rows = conn.execute(
            "SELECT delivery_date,status FROM subscription_deliveries "
            "ORDER BY delivery_date").fetchall()
        self.assertEqual([r[1] for r in rows], ["skipped", "scheduled", "scheduled"])
        self.assertEqual(rows[-1][0], outcome["replacement_date"])


class ApiTests(unittest.TestCase):
    def test_purchase_and_customer_routes_fail_closed_and_work(self):
        from unittest.mock import patch
        conn, rev, cfg, products = make_conn()
        self.addCleanup(conn.close)

        @contextmanager
        def db():
            with conn:
                yield conn

        @contextmanager
        def cursor_ctx(c):
            yield PortableCursor(c)

        def auth(authorization: str | None = Header(None)):
            if authorization != "owner":
                raise HTTPException(401)

        enabled = [False]
        context = lambda c: {"cfg": cfg, "products": products, "cities": CITIES,
                             "methods": {"bank": True, "bank_accounts": [
                                 {"id": "a1", "name": "Bank", "owner": "Owner",
                                  "reference": "SA000", "kind": "bank"}],
                                 "whatsapp": "966500000000", "moyasar": False},
                             "shop_active": True}
        app = FastAPI()
        app.include_router(make_subscription_purchase_router(
            db, auth, purchase_enabled=lambda: enabled[0],
            admin_enabled=lambda: enabled[0], secret=lambda: SECRET,
            context=context))
        client = TestClient(app)
        anchor = date.today() + timedelta(days=14)
        while anchor.weekday() != 0:
            anchor += timedelta(days=1)
        body = {"request_id": "api1", "customer_name": "Synthetic",
                "customer_phone": "0500000000", "plan_id": "week", "revision": rev,
                "city_id": "abha", "anchor": anchor.isoformat(),
                "address": "حي النزهة شارع الملك فهد", "window_start": "09:00",
                "window_end": "12:00",
                "delivery_dates": [anchor.isoformat(),
                                   (anchor + timedelta(days=2)).isoformat()],
                "method": "bank"}
        self.assertEqual(client.post("/api/subscription/purchase/quote",
                                     json=body).status_code, 503)
        enabled[0] = True
        with patch("app.subscription_purchase_api.subscription_read_cursor", cursor_ctx), \
                patch("app.subscription_purchase_api.complete_ready", return_value=True):
            quote = client.post("/api/subscription/purchase/quote", json=body)
            self.assertEqual(quote.status_code, 200, quote.text)
            accepted = {**body, "accepted": True,
                        "quote_token": quote.json()["quote_token"],
                        "quote_expires": quote.json()["quote_expires"]}
            result = client.post("/api/subscription/purchase/accept", json=accepted)
            self.assertEqual(result.status_code, 200, result.text)
            token = result.json()["customer_token"]
            view = client.get(f"/api/subscription/customer/{token}")
            self.assertEqual(view.status_code, 200)
            self.assertEqual(view.headers["cache-control"], "no-store")
            self.assertEqual(view.headers["referrer-policy"], "no-referrer")
            self.assertEqual(client.get(
                "/api/subscription/customer/" + "x" * 32).status_code, 404)
            # Admin policy + token rotation need auth.
            self.assertEqual(client.get(
                "/api/admin/subscription-complete/policy").status_code, 401)
            policy = client.get("/api/admin/subscription-complete/policy",
                                headers={"Authorization": "owner"})
            self.assertEqual(policy.status_code, 200)
            self.assertTrue(policy.json()["purchase_ready"])


if __name__ == "__main__":
    unittest.main()


class ConcurrencyTests(unittest.TestCase):
    def test_last_capacity_slot_sold_once_and_reserved_stock_unsellable(self):
        import tempfile, threading
        from pathlib import Path
        from types import SimpleNamespace
        from app import options as product_options
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "sub.db")
            seed, rev, cfg, products = make_conn(window_capacity=1)
            seed.commit()
            target = sqlite3.connect(path)
            seed.backup(target)
            target.close()
            seed.close()
            results, errors = [], []

            def buy(index):
                conn = sqlite3.connect(path, timeout=15)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA busy_timeout=15000")
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    request = purchase_request(
                        rev, request_id=f"race{index}",
                        customer_phone=f"050000000{index}")
                    quote = purchase_quote(conn, request, products, CITIES, cfg,
                                           SECRET, today=TODAY, now=NOW)
                    accepted = PurchaseAcceptance(
                        **request.model_dump(), accepted=True,
                        quote_token=quote["quote_token"],
                        quote_expires=quote["quote_expires"])
                    result = accept_purchase(
                        conn, PortableCursor(conn), accepted, products, CITIES,
                        cfg, SECRET, today=TODAY, now=NOW)
                    conn.commit()
                    results.append(result)
                except Exception as error:  # capacity loser
                    conn.rollback()
                    errors.append(error)
                finally:
                    conn.close()

            threads = [threading.Thread(target=buy, args=(i,)) for i in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(len(results), 1)
            self.assertEqual(len(errors), 1)
            # After payment+activation the reserved components cannot be sold.
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            cursor = PortableCursor(conn)
            result = results[0]
            record_collection(cursor, result["cycle_id"], "pay-race",
                              result["total_halalas"], receipt_verified=True)
            activate_paid_contract(conn, cursor, result["contract_id"],
                                   cfg=cfg, now=NOW)
            product = conn.execute("SELECT * FROM products WHERE id='abc'").fetchone()
            line = SimpleNamespace(variant_id="base", modifier_ids=[], quantity=7,
                                   expected_unit_halalas=None)
            with self.assertRaises(Exception):
                product_options.reserve(conn, product, line)
            conn.close()


class PostgresLiveWiringTests(unittest.TestCase):
    """Subscriptions run on every PostgreSQL mode; Moyasar only on
    postgres-live, behind its existing gates (payment package #284)."""

    def _main(self):
        from app import main
        return main

    def test_subscription_pg_covers_all_postgres_modes(self):
        from unittest.mock import patch
        main = self._main()
        for backend in ("postgres-preview", "postgres-manual", "postgres-live"):
            with patch.object(main, "DB_BACKEND", backend):
                self.assertTrue(main.subscription_pg(), backend)
        with patch.object(main, "DB_BACKEND", "sqlite"):
            self.assertFalse(main.subscription_pg())

    def test_purchase_and_admin_gates_open_on_postgres_live(self):
        import os
        from unittest.mock import patch
        main = self._main()
        env = {"LEAFREEF_ALLOW_SUBSCRIPTION_PURCHASE": "1",
               "LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ": "1",
               "LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE": "1"}
        with patch.object(main, "DB_BACKEND", "postgres-live"), \
                patch.object(main, "ALLOW_CHECKOUT", True), \
                patch.dict(os.environ, env):
            self.assertTrue(main.subscription_purchase_gate())
            self.assertTrue(main.subscription_complete_admin_gate())
        # Same gates stay shut without the environment opt-ins.
        with patch.object(main, "DB_BACKEND", "postgres-live"), \
                patch.object(main, "ALLOW_CHECKOUT", True), \
                patch.dict(os.environ, {k: "0" for k in env}):
            self.assertFalse(main.subscription_purchase_gate())
            self.assertFalse(main.subscription_complete_admin_gate())

    def test_moyasar_method_only_on_postgres_live_behind_gates(self):
        from unittest.mock import patch
        main = self._main()
        cfg = {"bank_active": "0", "whatsapp_active": "0", "whatsapp": "",
               "moyasar_active": "1"}
        gates = {"PAYMENT_KEY": "sk_live_FAKE",
                 "PUBLIC_URL": "https://example.test",
                 "ALLOW_LIVE_PAYMENTS": True}
        for backend, expected in (("postgres-live", True),
                                  ("postgres-manual", False),
                                  ("postgres-preview", False),
                                  ("sqlite", False)):
            with patch.object(main, "DB_BACKEND", backend), \
                    patch.multiple(main, **gates):
                methods = main.subscription_methods(None, cfg)
            self.assertEqual(methods["moyasar"], expected, backend)
        # Each existing gate still closes it on postgres-live.
        for closed in ({"PAYMENT_KEY": ""}, {"PAYMENT_KEY": "sk_test_FAKE"},
                       {"PUBLIC_URL": ""}, {"ALLOW_LIVE_PAYMENTS": False}):
            with patch.object(main, "DB_BACKEND", "postgres-live"), \
                    patch.multiple(main, **{**gates, **closed}):
                self.assertFalse(
                    main.subscription_methods(None, cfg)["moyasar"], closed)
        with patch.object(main, "DB_BACKEND", "postgres-live"), \
                patch.multiple(main, **gates):
            self.assertFalse(main.subscription_methods(
                None, {**cfg, "moyasar_active": "0"})["moyasar"])

    def test_moyasar_adapter_refuses_outside_postgres_live(self):
        import asyncio
        from unittest.mock import patch
        main = self._main()
        adapter = main._SubscriptionMoyasar()
        with patch.object(main, "DB_BACKEND", "postgres-manual"), \
                patch.object(main, "PAYMENT_KEY", "sk_live_FAKE"), \
                patch.object(main, "ALLOW_LIVE_PAYMENTS", True):
            self.assertFalse(asyncio.run(
                adapter.verify_invoice("inv_1", 1000)))
            with self.assertRaises(HTTPException):
                asyncio.run(adapter.create_invoice(
                    contract_id="c1", cycle_id="cy1", total_halalas=1000,
                    customer_token="t", callback_token="cb"))
