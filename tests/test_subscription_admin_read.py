"""Portable query qualification and shared native PostgreSQL fixture."""
import json
from datetime import date
from dataclasses import asdict
import sqlite3
import unittest

from app.subscription_dashboard import subscription_summary
from app.subscription_admin_read import list_contracts, list_contract_cycles, list_cycle_deliveries, list_contract_payments
from app.subscription_agreements import AgreementTerms
from app.subscription_schema import DDL
from app.subscription_snapshots import PlanDraft, canonical_json


class SQLiteAdapter:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, query, values=()):
        return self.conn.execute(query.replace("%s", "?"), values)


def seed(conn):
    for statement in DDL:
        conn.execute(statement)
    terms = AgreementTerms("basic", "Basic", "weekly", 2, 5000, True, 0)
    legacy = canonical_json(asdict(terms))
    draft = PlanDraft("a"*64, terms, "a", (canonical_json([{"id": "x"}]),)*2)
    conn.execute("INSERT INTO subscription_customers VALUES (%s,%s,%s,%s)", ("u", "Synthetic", "secret-phone", "now"))
    for cid, state, raw in (("a", "active", draft.serialize()), ("b", "pending", legacy), ("c", "canceled", legacy)):
        conn.execute("INSERT INTO subscription_contracts VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     (cid, "u", "req-"+cid, raw, "2027-01-01", state, "now"))
    for cid, contract, index, start, end in (("x","a",0,"2027-01-01","2027-01-08"), ("y","a",1,"2027-01-08","2027-01-15"), ("z","c",0,"2027-01-01","2027-01-08")):
        conn.execute("INSERT INTO subscription_cycles VALUES (%s,%s,%s,%s,%s,%s)", (cid,contract,index,start,end,5000))
    for pid, cycle, amount in (("p1","x",1000),("p2","x",2000),("p3","y",5000),("p4","z",1000)):
        conn.execute("INSERT INTO subscription_payments VALUES (%s,%s,%s,%s,%s)", (pid,cycle,"req-"+pid,amount,"now"))
    for did, cycle, day, state in (("d1","x","2027-01-02","delivered"),("d2","x","2027-01-03","scheduled"),("d3","y","2027-01-09","canceled"),("d4","y","2027-01-10","preparing")):
        conn.execute("INSERT INTO subscription_deliveries VALUES (%s,%s,%s,%s,%s,%s)", (did,cycle,day,"[]",'{"address":"secret-address"}',state))


def assert_projection(test, conn):
    page = list_contracts(conn, limit=2)
    test.assertEqual([x["id"] for x in page["items"]], ["a","b"])
    test.assertEqual(page["next_after"], "b")
    first, empty = page["items"]
    test.assertEqual((first["scheduled_due_halalas"], first["collected_halalas"], first["remaining_halalas"], first["cycle_count"]), (10000,8000,2000,2))
    test.assertEqual(first["earliest_open_delivery"], "2027-01-03")
    test.assertEqual(first["latest_cycle_end"],"2027-01-15")
    test.assertEqual((empty["latest_cycle_end"],empty["renewal_state"],empty["renewal_days"]),(None,"inactive",None))
    test.assertEqual((empty["remaining_halalas"], empty["agreed_cycle_halalas"], empty["earliest_open_delivery"]), (0,5000,None))
    canceled = list_contracts(conn, after="b")["items"][0]
    test.assertEqual((canceled["status"], canceled["remaining_halalas"]), ("canceled",4000))
    test.assertEqual((canceled["latest_cycle_end"],canceled["renewal_state"],canceled["renewal_days"]),("2027-01-08","inactive",None))
    for day, state, days in (("2027-01-07","upcoming",8),("2027-01-08","due",7),("2027-01-15","due",0),("2027-01-16","overdue",-1)):
        item = list_contracts(conn,status="active",today=date.fromisoformat(day))["items"][0]
        test.assertEqual((item["renewal_state"],item["renewal_days"]),(state,days))
    cycles = list_contract_cycles(conn,"a",limit=1)
    test.assertEqual(cycles["next_after"],0)
    test.assertEqual((cycles["items"][0]["remaining_halalas"], cycles["items"][0]["delivery_count"]), (2000,2))
    first_cycle=cycles["items"][0]
    test.assertEqual((first_cycle["delivered_count"],first_cycle["open_count"],first_cycle["canceled_count"]), (1,1,0))
    second_cycle=list_contract_cycles(conn,"a",after_index=0)["items"][0]
    test.assertEqual(second_cycle["remaining_halalas"],0)
    test.assertEqual((second_cycle["delivery_count"],second_cycle["delivered_count"],second_cycle["open_count"],second_cycle["canceled_count"]), (2,0,1,1))
    empty_cycle=list_contract_cycles(conn,"c")["items"][0]
    test.assertEqual((empty_cycle["delivery_count"],empty_cycle["delivered_count"],empty_cycle["open_count"],empty_cycle["canceled_count"]), (0,0,0,0))
    for state, expected in (("outstanding",[0]),("unpaid",[]),("partial",[0]),("paid",[1])):
        filtered = list_contract_cycles(conn,"a",payment_state=state,limit=1)
        test.assertEqual([c["index"] for c in filtered["items"]], expected)
        test.assertIsNone(filtered["next_after"])
    test.assertEqual(list_contract_cycles(conn,"a",payment_state="outstanding",after_index=0)["items"],[])
    test.assertEqual(list_contract_cycles(conn,"c",payment_state="paid")["items"],[])
    deliveries = list_cycle_deliveries(conn,"a","x")
    test.assertEqual([d["status"] for d in deliveries], ["delivered","scheduled"])
    test.assertEqual(list_cycle_deliveries(conn,"b","x"), [])
    test.assertEqual(list_contracts(conn,status="active",customer_id="u")["items"], [first])
    test.assertEqual(list_contracts(conn,customer_id="other"), {"items": [], "next_after": None})
    test.assertNotIn("secret-", json.dumps([page,cycles,deliveries]))
    test.assertNotIn("terms_json", first)
    ledger = list_contract_payments(conn, "a", limit=2)
    test.assertEqual([p["id"] for p in ledger["items"]], ["p3", "p2"])
    test.assertEqual(ledger["next_after"], "p2")
    test.assertEqual(ledger["items"][0], {"id":"p3", "amount_halalas":5000, "created":"now",
        "cycle_index":1, "start_date":"2027-01-08", "end_date":"2027-01-15"})
    older = list_contract_payments(conn,"a",after=ledger["next_after"])
    test.assertEqual([p["id"] for p in older["items"]], ["p1"])
    test.assertIsNone(older["next_after"])
    test.assertEqual(sum(p["amount_halalas"] for p in ledger["items"] + older["items"]), first["collected_halalas"])
    test.assertEqual([p["id"] for p in list_contract_payments(conn,"a",cycle_id="x")["items"]], ["p2","p1"])
    for kwargs in ({"cycle_id":"z"}, {"after":"p4"}, {"cycle_id":"x","after":"p3"}):
        test.assertEqual(list_contract_payments(conn,"a",**kwargs), {"items":[],"next_after":None})
    test.assertEqual(list_contract_payments(conn,"b"), {"items":[],"next_after":None})
    test.assertEqual([p["id"] for p in list_contract_payments(conn,"c")["items"]], ["p4"])
    test.assertNotIn("request_id", json.dumps(ledger))
    test.assertNotIn("secret-", json.dumps(ledger))
    def ids(**kwargs):
        return [x["id"] for x in list_contracts(conn, **kwargs)["items"]]
    def focus(attention, day, **kwargs):
        return ids(attention=attention, today=date.fromisoformat(day), **kwargs)
    test.assertEqual(ids(search="  sYnTh  "), ["a","b","c"])
    test.assertEqual(ids(search="a"), ["a"])
    test.assertEqual(ids(search="secret-phone"), [])
    for literal in ("%", "_", "!", "' OR 1=1 --"):
        test.assertEqual(ids(search=literal), [])
    test.assertEqual(ids(search="Synthetic", attention="balance", status="active"), ["a"])
    test.assertEqual(ids(search="Synthetic", attention="balance", after="a"), ["c"])
    test.assertEqual(list_contracts(conn,search="Synthetic",limit=1)["next_after"], "a")
    test.assertEqual(ids(attention="balance"), ["a","c"])
    test.assertEqual(ids(attention="balance", status="active"), ["a"])
    test.assertEqual(ids(attention="balance", after="a"), ["c"])
    test.assertEqual(list_contracts(conn, attention="balance", limit=1)["next_after"], "a")
    test.assertEqual(focus("renewal_due", "2027-01-08"), ["a"])
    test.assertEqual(focus("renewal_due", "2027-01-08", after="a"), [])
    test.assertEqual(focus("renewal_due", "2027-01-08", search="Synthetic"), ["a"])
    test.assertEqual(focus("renewal_due", "2027-01-15"), ["a"])
    test.assertEqual(focus("renewal_due", "2027-01-07"), [])
    test.assertEqual(focus("renewal_overdue", "2027-01-15"), [])
    test.assertEqual(focus("renewal_overdue", "2027-01-16"), ["a"])
    test.assertEqual(focus("deliveries_today", "2027-01-03"), ["a"])
    test.assertEqual(focus("deliveries_today", "2027-01-10"), ["a"])
    test.assertEqual(focus("deliveries_today", "2027-01-02"), [])
    test.assertEqual(focus("deliveries_today", "2027-01-09"), [])
    for day in ("2027-01-07","2027-01-08","2027-01-15","2027-01-16"):
        summary = subscription_summary(conn, today=date.fromisoformat(day))
        test.assertEqual(len(focus("renewal_due", day)), summary["renewal_due"])
        test.assertEqual(len(focus("renewal_overdue", day)), summary["renewal_overdue"])
        test.assertEqual(len(ids(attention="balance")), summary["contracts_with_balance"])


class SubscriptionAdminReadTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.conn = SQLiteAdapter(self.db)
        seed(self.conn)

    def test_projection_and_pagination(self):
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        assert_projection(self,self.conn)

    def test_invalid_inputs(self):
        for args in ({"limit": True},{"limit": 101},{"after": "'"},{"status": "unknown"},{"attention":"unknown"},{"attention":[]},{"attention":"renewal_due","today":"2027-01-01"},{"customer_id": []},{"search":[]},{"search":" "},{"search":"x"*101},{"search":"a\x00"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                list_contracts(self.conn,**args)
        with self.assertRaises(ValueError):
            list_contract_cycles(self.conn,"a",after_index=True)
        with self.assertRaises(ValueError):
            list_cycle_deliveries(self.conn,"a","x;")

    def test_renewal_priority_by_end_date_then_id_before_pagination(self):
        raw = self.conn.execute("SELECT terms_json FROM subscription_contracts WHERE id='a'").fetchone()[0]
        for cid, end in (("d","2027-01-10"),("e","2027-01-10"),("f","2027-01-12"),("g",None)):
            self.conn.execute("INSERT INTO subscription_contracts VALUES (%s,%s,%s,%s,%s,%s,%s)",
                              (cid,"u","req-"+cid,raw,"2027-01-01","active","now"))
            if end:
                self.conn.execute("INSERT INTO subscription_cycles VALUES (%s,%s,%s,%s,%s,%s)",
                                  ("cy-"+cid,cid,0,"2027-01-01",end,5000))
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        today=date(2027,1,8)
        for attention, day in (("renewal_due",today),("renewal_overdue",date(2027,1,16))):
            seen, cursor=[],None
            for _ in range(4):
                page=list_contracts(self.conn,attention=attention,today=day,after=cursor,limit=1,search="Synthetic")
                seen.extend(c["id"] for c in page["items"])
                cursor=page["next_after"]
            self.assertEqual(seen,["d","e","f","a"])
            self.assertIsNone(cursor)
            self.assertEqual(list_contracts(self.conn,attention=attention,today=day,after="missing")["items"],[])
        unscheduled=list_contracts(self.conn,search="g",today=today)["items"][0]
        self.assertEqual((unscheduled["renewal_state"],unscheduled["renewal_days"],unscheduled["latest_cycle_end"]),("unscheduled",None,None))

    def test_financial_state_before_pagination_and_zero_payment(self):
        for idx in (2,3):
            self.conn.execute("INSERT INTO subscription_cycles VALUES (%s,%s,%s,%s,%s,%s)",
                              (f"cycle{idx}", "a", idx, "2027-01-15", "2027-01-22", 5000))
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        first = list_contract_cycles(self.conn,"a",payment_state="outstanding",limit=1)
        self.assertEqual(first["next_after"],0)
        second = list_contract_cycles(self.conn,"a",payment_state="outstanding",after_index=0,limit=1)
        self.assertEqual(second["items"][0]["index"],2)
        self.assertEqual(second["next_after"],2)
        final = list_contract_cycles(self.conn,"a",payment_state="outstanding",after_index=2,limit=1)
        self.assertEqual(final["items"][0]["index"],3)
        self.assertIsNone(final["next_after"])
        self.assertEqual([c["index"] for c in list_contract_cycles(self.conn,"a",payment_state="unpaid")["items"]],[2,3])
        for invalid in ("unknown",[],True):
            with self.assertRaises(ValueError):
                list_contract_cycles(self.conn,"a",payment_state=invalid)

    def test_ledger_past_100_receipts_without_duplicates(self):
        for i in range(105):
            self.conn.execute("INSERT INTO subscription_payments VALUES (%s,%s,%s,%s,%s)",
                              (f"bulk{i:03}", "x", f"bulk-request{i}", 1, "2027-01-01T00:00:00+00:00"))
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        seen, after = [], None
        while True:
            page = list_contract_payments(self.conn,"a",cycle_id="x",after=after,limit=15)
            seen.extend(page["items"])
            after = page["next_after"]
            if after is None:
                break
        self.assertEqual(len(seen),107)
        self.assertEqual(len({p["id"] for p in seen}),107)
        self.assertEqual(sum(p["amount_halalas"] for p in seen),3105)
        self.assertEqual([p["id"] for p in seen[:3]],["p2","p1","bulk104"])

    def test_invalid_ledger_requests(self):
        for kwargs in ({"limit":0},{"limit":True},{"after":"x;"},{"cycle_id":"bad/id"}):
            with self.assertRaises(ValueError):
                list_contract_payments(self.conn,"a",**kwargs)

    def test_arabic_and_literal_search(self):
        self.conn.execute("UPDATE subscription_customers SET name=%s WHERE id='u'", ("أحمد 100%_!",))
        for term in ("أحمد", "100%_!", "%", "_", "!"):
            self.assertEqual([r["id"] for r in list_contracts(self.conn,search=term)["items"]], ["a","b","c"])
        self.assertEqual(list_contracts(self.conn,search="100X")["items"], [])

    def test_overpayment_not_hidden_by_other_cycles(self):
        self.conn.execute("INSERT INTO subscription_payments VALUES ('bad','y','bad',1,'now')")
        with self.assertRaises(ValueError):
            list_contracts(self.conn)
        with self.assertRaises(ValueError):
            list_contract_cycles(self.conn,"a")
        for state in ("outstanding","unpaid","partial","paid"):
            with self.assertRaises(ValueError):
                list_contract_cycles(self.conn,"a",payment_state=state)


    def test_empty_and_unknown(self):
        self.assertEqual(list_contracts(self.conn,status="paused"), {"items": [], "next_after": None})
        self.assertEqual(list_contracts(self.conn,status="completed"), {"items": [], "next_after": None})
        self.assertEqual(list_contract_cycles(self.conn,"missing"), {"items": [], "next_after": None})
        self.assertEqual(list_cycle_deliveries(self.conn,"missing","missing"), [])

    def test_malformed_snapshot_fails_without_guessing_price(self):
        self.conn.execute("UPDATE subscription_contracts SET terms_json='{}' WHERE id='a'")
        with self.assertRaises((ValueError, TypeError)):
            list_contracts(self.conn)
